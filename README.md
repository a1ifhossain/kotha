# Kotha

A phone assistant for a clinic that speaks Bangla and English. Callers describe their problem in their own words, pick a time, and get an appointment, or cancel one. Speech to text, the conversation and the voice all run on a laptop CPU.

**Stack:** Python, sherpa-onnx, ONNX Runtime, Silero VAD, Piper, llama.cpp (Qwen3.5-2B, optional), FastAPI, WebSockets, SQLite, GitHub Actions

![A Bangla call: the assistant finds a time and books it](docs/demo.gif)

**Demo video, with sound** (2½ minutes; the caller is a synthetic voice, the assistant's answers are live; also in [docs](docs/demo.mp4)):

https://github.com/user-attachments/assets/e52fb680-6552-44aa-b4ff-2c2a4e0a8a76

## Features

- Talks in Bangla or English, through the microphone or by typing
- Callers can answer in any order, ask something in between, change their mind, or talk over it
- Reads everything back and books only after a clear yes
- Sends emergencies to 999 and hands over to a person when it does not understand
- Shows on screen what it has understood and where the answering time went

| | |
| --- | --- |
| **A booked call**<br>![A booked call](docs/booked.png) | **An emergency goes first**<br>![An emergency](docs/emergency.png) |

## Run it

You need [uv](https://docs.astral.sh/uv/). The models are about 390 MB.

```sh
uv sync
uv run python -m kotha.download
uv run uvicorn kotha.api:app --port 8303
```

Open <http://localhost:8303>. **Play a sample call** needs no microphone.

The language model is optional. Any server with an OpenAI-style API works, for example [llama.cpp](https://github.com/ggml-org/llama.cpp):

```sh
llama-server -m Qwen3.5-2B-Q4_K_M.gguf --port 8399
export KOTHA_LLM_URL=http://localhost:8399/v1      # PowerShell: $env:KOTHA_LLM_URL = "..."
```

The clinic, its doctors and its hours are in [clinic.json](kotha/clinic.json). They are made up.

## How it works

```mermaid
flowchart LR
    M[Microphone] --> V[Voice detector<br>and turn taking]
    V --> R[Speech to text<br>with expected words]
    R --> U[Rules, then a<br>language model]
    U --> D[Dialogue in code]
    D <--> C[(Timetable and<br>appointments)]
    D --> S[Voice] --> P[Speaker]
    V -->|caller interrupts| S
```

**The language model never decides.** It only sorts a sentence into a fixed list of intents and departments. Days, times and phone numbers are read by [plain code](kotha/words.py), and every reply is a [template](kotha/replies.toml) filled from the timetable. So it cannot invent a free time or a booking.

**Expected words.** After "which time?", the recogniser is [told to expect](kotha/hints.py) times. The read-back gets no such hints on purpose: a hint can make it hear a word that nobody said, and an imagined "yes" would book an appointment.

**Turn taking.** Recognition starts after 0.25 s of silence, while the assistant [still waits](kotha/turns.py) to be sure the caller has finished. That hides most of its time. After asking for a phone number it waits longer, because people pause there.

**Phone numbers.** A Bangladeshi mobile number has eleven digits and starts with 013 to 019. That is enough to repair a misheard digit or two. If it is not, the assistant asks for the number in two parts. The caller always hears it again before booking.

**Two callers, one slot.** A unique index in the database decides who was first, not a check in the code.

## Results

**Whole calls.** 20 simulated calls each: a synthetic caller has a goal, speaks with one of 15 voices, listens to the read-back and corrects mistakes. A call counts when exactly the right appointment is in the database.

| Sound | Right appointment | Turns (6 is the fewest) |
| --- | --- | --- |
| Clean | 18 of 20 | 7.0 |
| Phone line, 8 kHz | 19 of 20 | 6.7 |
| Other people talking, 10 dB quieter | 4 of 20 | 13.8 |

None of the 60 calls booked a wrong appointment. The 19 that failed ended without one. Talk in the background is the weak spot, and it needs noise suppression before real use. Twenty calls are few, so these numbers move: an earlier version got 8 of 20 there.

**Expected words.** Answers understood, out of 20 each, with other people talking:

| Hints | Day | Time | Phone number at once |
| --- | --- | --- | --- |
| Without | 19 | 9 | 8 |
| With | 20 | 18 | 12 |

**Is the language model worth it?** 60 typed health problems in people's own words, none of them used for writing the rules or the prompt:

| | Right | Emergencies found |
| --- | --- | --- |
| Rules alone | 35 of 60 | 3 of 15 |
| Qwen3.5-2B alone | 46 of 60 | 11 of 15 |
| Rules, then the model | 49 of 60 | 11 of 15 |

The rules had looked nearly perfect on the sentences they were written with. On new ones they missed most emergencies, so when a model is connected, it reads every description of a problem. It adds about 1.5 s to that turn on this CPU.

**Rules on other sentences** (days, times, numbers, yes and no, side questions): 67 of 80 held-out sentences understood completely, in a few milliseconds.

**How long to wait.** 100 recorded sentences by real speakers ([FLEURS](https://huggingface.co/datasets/google/fleurs), 13 s each). Every early end would interrupt someone:

| Silence before answering | Sentences left whole |
| --- | --- |
| 0.50 s | 72 |
| 0.65 s (usual) | 80 |
| 1.10 s (phone numbers) | 93 |

Answers on the phone are much shorter than these sentences, and 1 of the 397 spoken by the simulated callers were cut in two.

**Speech to text.** Word error rate on the same recordings: 0.196 for the model used here, 0.176 for a [NeMo FastConformer](https://huggingface.co/Sporer/sherpa-onnx-nemo-fastconformer-ctc-bn-int8). The first one stays because it can take hints and held up better in noise.

## Known limits

- No recordings of real callers were used. The simulated callers are synthetic voices, which speak more clearly and evenly than people do.
- The test sentences were written by a language model that had not seen the rules. They are not taken from real calls.
- Other people talking near the caller make most calls fail.
- It misses some emergencies, above all without the language model, so it must not be the only way to reach a clinic.
- Department words and hints cover everyday Bangla, not regional dialects.
- Anyone who knows a phone number and the day can cancel that appointment. A real clinic should check the caller's number or send a code.
- It runs in the browser. Connecting it to a phone line needs a SIP or Twilio bridge.
- It was only tried with one call at a time.

## Working on the code

```sh
uv run pytest
uv run ruff check .
```

The tests need no models. To repeat the measurements:

```sh
uv run python -m kotha.download --benchmark
uv run python -m eval.calls clean 20        # or people, phone
uv run python -m eval.answers people 0      # 0 is without hints, 3 with
uv run python -m eval.problems --model --even
uv run python -m eval.callers
uv run python -m eval.patience
uv run python -m eval.asr kotha             # or ctc
```

## Models

| Part | Model | Licence |
| --- | --- | --- |
| Voice detector | [Silero VAD](https://github.com/snakers4/silero-vad) | MIT |
| Bangla speech to text | [vosk-model-small-streaming-bn](https://huggingface.co/alphacep/vosk-model-small-streaming-bn) | Apache-2.0 |
| English speech to text | [Moonshine base](https://github.com/moonshine-ai/moonshine) | MIT |
| Bangla voice | [Piper bn_BD google](https://huggingface.co/rhasspy/piper-voices), trained on OpenSLR 37 and CMU Indic | CC BY-SA 4.0 data |
| English voice | [Piper en_US amy](https://huggingface.co/rhasspy/piper-voices) | see its model card |

The `piper-tts` package is GPL-3.0. A closed-source product would need another way to run the voices.
