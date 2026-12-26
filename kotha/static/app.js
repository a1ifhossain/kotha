const $ = (id) => document.getElementById(id);
const RATE = 16000;
const FRAME = 512;

let call = null;
let departments = {};

const MIC = `registerProcessor("mic", class extends AudioWorkletProcessor {
  constructor() { super(); this.held = new Float32Array(${FRAME}); this.count = 0; }
  process([input]) {
    for (const sample of input[0] ?? []) {
      this.held[this.count++] = sample;
      if (this.count === ${FRAME}) { this.port.postMessage(this.held.slice()); this.count = 0; }
    }
    return true;
  }
});`;

// --- a call ---------------------------------------------------------------------------

class Call {
  constructor(language, sample) {
    this.language = language;
    this.sample = sample;
    this.out = new AudioContext();
    this.level = this.out.createAnalyser();
    this.level.fftSize = 1024;
    this.level.connect(this.out.destination);
    this.playing = new Set();
    this.next = 0;
    this.saidAll = false;
    this.over = "";
  }

  async start() {
    status("Loading the voice models…");
    if (!this.sample) await this.openMicrophone();
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    this.socket = new WebSocket(`${scheme}://${location.host}/api/call/${this.language}`);
    this.socket.binaryType = "arraybuffer";
    this.socket.onmessage = ({ data }) => (typeof data === "string" ? this.event(JSON.parse(data)) : this.play(data));
    this.socket.onclose = () => this === call && hangUp(this.over || "The connection was closed.");
    if (this.sample) await this.startSample();
  }

  async openMicrophone() {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    this.input = new AudioContext({ sampleRate: RATE });
    const url = URL.createObjectURL(new Blob([MIC], { type: "text/javascript" }));
    await this.input.audioWorklet.addModule(url);
    URL.revokeObjectURL(url);
    const node = new AudioWorkletNode(this.input, "mic");
    const source = this.input.createMediaStreamSource(this.stream);
    source.connect(node);
    source.connect(this.watch(this.input));
    node.port.onmessage = ({ data }) => this.feed(data);
  }

  watch(context) {
    this.heardLevel = context.createAnalyser();
    this.heardLevel.fftSize = 1024;
    return this.heardLevel;
  }

  feed(samples) {
    if (this.socket?.readyState !== WebSocket.OPEN) return;
    this.socket.send(Int16Array.from(samples, (s) => Math.max(-1, Math.min(1, s)) * 32767));
  }

  // The sample caller is a synthetic voice. Its sound takes the same way as a microphone's.
  async startSample() {
    const lines = await (await fetch(`api/sample/${this.language}`)).json();
    this.lines = await Promise.all(
      lines.map(async (_, i) => {
        const bytes = await (await fetch(`api/sample/${this.language}/${i}`)).arrayBuffer();
        return Float32Array.from(new Int16Array(bytes), (s) => s / 32768);
      }),
    );
    this.watch(this.out);
    this.heardLevel.connect(this.out.destination);
    this.waiting = [];
    let sent = 0;
    const began = performance.now();
    this.timer = setInterval(() => {
      const due = ((performance.now() - began) / 1000) * RATE;
      for (; sent < due; sent += FRAME) this.feed(this.waiting.shift() ?? new Float32Array(FRAME));
    }, 30);
    this.sayLine();
  }

  sayLine() {
    if (!this.lines?.length || !this.idle || this !== call) return;
    this.idle = false;
    setTimeout(() => {
      const line = this.lines.shift();
      if (this !== call) return;
      const buffer = this.out.createBuffer(1, line.length, RATE);
      buffer.copyToChannel(line, 0);
      const source = new AudioBufferSourceNode(this.out, { buffer });
      source.connect(this.heardLevel);
      source.start();
      for (let i = 0; i < line.length; i += FRAME) {
        const frame = new Float32Array(FRAME);
        frame.set(line.subarray(i, i + FRAME));
        this.waiting.push(frame);
      }
    }, 450);
  }

  // --- from the server ---

  event(message) {
    if (message.type === "ready") {
      this.rate = message.rate;
      $("text").disabled = $("send").disabled = false;
    } else if (message.type === "listening") {
      status("Listening…");
    } else if (message.type === "heard") {
      bubble("caller", message.text);
    } else if (message.type === "reply") {
      this.saidAll = false;
      this.bubble = bubble("assistant", message.text);
      showState(message.state);
      showAppointments();
      status("Speaking…");
    } else if (message.type === "timing") {
      showTiming(message.seconds);
    } else if (message.type === "stop") {
      this.stop();
    } else if (message.type === "said" || message.type === "end") {
      this.saidAll = true;
      if (message.why) this.over = message.why === "handoff" ? "Passed to the front desk." : "The call has ended.";
      this.finished();
    }
  }

  play(bytes) {
    const samples = Float32Array.from(new Int16Array(bytes), (s) => s / 32768);
    const buffer = this.out.createBuffer(1, samples.length, this.rate);
    buffer.copyToChannel(samples, 0);
    const source = new AudioBufferSourceNode(this.out, { buffer });
    source.connect(this.level);
    this.next = Math.max(this.next, this.out.currentTime + 0.02);
    source.start(this.next);
    this.next += buffer.duration + 0.18; // a breath between sentences
    this.playing.add(source);
    source.onended = () => {
      this.playing.delete(source);
      this.finished();
    };
  }

  finished() {
    if (!this.saidAll || this.playing.size) return;
    if (this.over) return hangUp(this.over);
    this.saidAll = false;
    this.socket.send(JSON.stringify({ type: "played" }));
    status("Your turn");
    this.idle = true;
    this.sayLine();
  }

  stop() {
    for (const source of this.playing) {
      source.onended = null;
      source.stop();
    }
    if (this.playing.size) this.bubble?.classList.add("cut");
    this.playing.clear();
    this.next = 0;
  }

  close() {
    clearInterval(this.timer);
    this.stop();
    this.stream?.getTracks().forEach((track) => track.stop());
    this.socket?.close();
    this.input?.close();
    this.out.close();
  }
}

async function start(sample) {
  if (call) return;
  $("talked").replaceChildren();
  showState({});
  call = new Call(document.querySelector("[name=language]:checked").value, sample);
  inCall(true);
  try {
    await call.start();
  } catch (error) {
    const refused = error.name === "NotAllowedError" || error.name === "NotFoundError";
    hangUp(refused ? "No microphone. Allow it in the browser, or play the sample call." : `Could not start: ${error.message}`);
  }
}

function hangUp(why) {
  const ending = call;
  call = null;
  ending?.close();
  inCall(false);
  bubble("note", why);
  status("Not in a call");
  showAppointments();
}

function inCall(yes) {
  $("talk").hidden = $("sample").hidden = yes;
  $("hang").hidden = !yes;
  $("language").disabled = yes;
  if (!yes) $("text").disabled = $("send").disabled = true;
}

// --- the screen -----------------------------------------------------------------------

const status = (text) => ($("status").textContent = text);

function bubble(kind, text) {
  const item = document.createElement("li");
  item.className = kind;
  item.textContent = text;
  $("talked").append(item);
  item.scrollIntoView({ block: "nearest" });
  return item;
}

const nice = {
  goal: (v) => ({ book: "Book", cancel: "Cancel" })[v] ?? "",
  department: (v) => departments[v]?.name.en ?? "",
  day: (v) => (v ? new Date(`${v}T00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) : ""),
  time: (v) => v ?? "",
  phone: (v) => v ?? "",
};

function showState(state) {
  for (const cell of document.querySelectorAll("#state dd")) {
    const field = cell.dataset.field;
    const text = nice[field](state[field]);
    const changed = text && text !== cell.textContent;
    cell.textContent = text;
    cell.classList.toggle("asked", !text && state.asked === field);
    cell.classList.remove("new");
    if (changed) requestAnimationFrame(() => cell.classList.add("new"));
  }
}

const STAGES = [
  ["wait", "Making sure you have finished"],
  ["behind", "Speech to text after that"],
  ["decide", "Deciding what to say"],
  ["voice", "Speaking the first sentence"],
];
const COLOURS = { wait: "wait", behind: "recognize", decide: "decide", voice: "voice" };

function showTiming(seconds) {
  if (seconds.wait === undefined) return;
  const total = STAGES.reduce((sum, [name]) => sum + seconds[name], 0);
  $("total").innerHTML = `<strong>${total.toFixed(2)} s</strong> from your last word to its first`;
  $("bars").replaceChildren();
  $("legend").replaceChildren();
  for (const [name, label] of STAGES) {
    const bar = document.createElement("i");
    bar.style.cssText = `flex:${seconds[name]};background:var(--${COLOURS[name]})`;
    $("bars").append(bar);
    const item = document.createElement("li");
    const key = document.createElement("i");
    key.style.background = `var(--${COLOURS[name]})`;
    const text = document.createElement("span");
    text.append(key, label);
    item.append(text, `${Math.round(seconds[name] * 1000)} ms`);
    $("legend").append(item);
  }
}

async function showAppointments() {
  const rows = await (await fetch("api/appointments")).json();
  $("appointments").replaceChildren(
    ...rows.map((row) => {
      const item = document.createElement("li");
      const when = new Date(row.starts_at);
      const day = when.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
      const phone = document.createElement("small");
      phone.textContent = row.phone;
      item.append(`${day}, ${row.starts_at.slice(11, 16)}, ${nice.department(row.department)}`, phone);
      return item;
    }),
  );
  if (!rows.length) $("appointments").textContent = "None yet.";
}

const meter = $("meter").getContext("2d");
const wave = new Float32Array(1024);
function draw() {
  const { width, height } = $("meter");
  meter.clearRect(0, 0, width, height);
  const styles = getComputedStyle(document.documentElement);
  for (const [analyser, colour] of [[call?.level, "--brand"], [call?.heardLevel, "--caller"]]) {
    if (!analyser) continue;
    analyser.getFloatTimeDomainData(wave);
    meter.fillStyle = styles.getPropertyValue(colour);
    const bars = 72;
    for (let i = 0; i < bars; i++) {
      const part = wave.subarray((i * 1024) / bars, ((i + 1) * 1024) / bars);
      const size = Math.min(1, 2.2 * Math.max(...part.map(Math.abs))) * height;
      if (size > 1) meter.fillRect((i * width) / bars, (height - size) / 2, width / bars - 4, size);
    }
  }
  if (!call) {
    meter.fillStyle = styles.getPropertyValue("--line");
    meter.fillRect(0, height / 2 - 1, width, 2);
  }
  requestAnimationFrame(draw);
}

$("talk").onclick = () => start(false);
$("sample").onclick = () => start(true);
$("hang").onclick = () => hangUp("You hung up.");
$("form").onsubmit = (event) => {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text || !call) return;
  call.socket.send(JSON.stringify({ type: "text", text }));
  $("text").value = "";
};

fetch("api/clinic").then((r) => r.json()).then((clinic) => {
  departments = clinic.departments;
  showAppointments();
});
draw();
