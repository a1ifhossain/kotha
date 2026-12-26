"""One live call: sound in, sound out, and what happens when both sides talk at once."""

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from .clinic import Clinic
from .dialogue import Call, Reply
from .hints import HINTS
from .speech import FRAME, Voice, VoiceDetector
from .turns import PATIENCE, SECOND, USUAL_PATIENCE, Turns
from .understand import LanguageModel, understand

SILENCE = 9.0  # seconds without a word before the assistant asks whether anyone is there

Send = Callable[[dict | bytes], Awaitable[None]]


@dataclass
class Models:
    """Loaded once and shared by all calls in one language."""

    recognizer: Callable[..., str]
    voice: Voice


class Session:
    """Feed it frames of sound with `listen`; it answers through `send`.

    `send` gets events as dictionaries and speech as bytes (16-bit samples).
    """

    def __init__(
        self,
        clinic: Clinic,
        models: Models,
        detector: VoiceDetector,
        send: Send,
        language: str = "bn",
        model: LanguageModel | None = None,
        now: Callable[[], datetime] = datetime.now,
    ):
        self.call = Call(
            clinic, language, lambda text, asked, today: understand(text, asked, today, model), now
        )
        self._models, self._detector, self._send = models, detector, send
        self._turns = Turns()
        self._rest = np.zeros(0, np.float32)
        self._early: asyncio.Task | None = None  # recognition started during a pause
        self._speaking: asyncio.Task | None = None
        self._cut: Reply | None = None  # a reply the caller talked over
        self._idle = 0  # frames since either side said something
        self.ended = False

    async def start(self) -> None:
        self._say(self.call.greet(), {})

    async def close(self) -> None:
        for task in (self._early, self._speaking):
            if task and not task.done():
                task.cancel()

    # --- listening ----------------------------------------------------------------------

    async def listen(self, samples: np.ndarray) -> None:
        """Take sound of any length: 16,000 samples a second, from -1 to 1."""
        self._rest = np.concatenate([self._rest, samples])
        while len(self._rest) >= FRAME and not self.ended:
            frame, self._rest = self._rest[:FRAME], self._rest[FRAME:]
            await self._hear_frame(frame)

    async def _hear_frame(self, frame: np.ndarray) -> None:
        event = self._turns.push(frame, self._detector(frame))
        if event == "start":
            if self._turns.assistant_speaks:
                self._cut = self._reply
                await self._stop_speaking()
            await self._send({"type": "listening"})
        elif event == "pause":
            # Most pauses are the end, so the wait for more words is used to recognise these.
            self._early = asyncio.create_task(self._recognize(self._turns.audio()))
        elif event == "resume" and self._early:
            self._early.cancel()
            self._early = None
        elif event == "end":
            await self._finish_turn()

        busy = self._turns.talking or self._turns.assistant_speaks
        self._idle = 0 if busy or event else self._idle + 1
        if self._idle >= SILENCE * SECOND:
            self._idle = 0
            self._say(self.call.silence(), {})

    async def _recognize(self, audio: np.ndarray) -> tuple[str, float]:
        start = time.perf_counter()
        hints = HINTS.get(self.call.asked, ())
        text = await asyncio.to_thread(self._models.recognizer, audio, hints)
        return text, time.perf_counter() - start

    async def _finish_turn(self) -> None:
        waited = self._turns.quiet / SECOND
        ended = time.perf_counter()
        early, self._early = self._early, None
        text, spent = await (early or self._recognize(self._turns.audio()))
        behind = time.perf_counter() - ended  # recognition that did not fit into the pause
        await self.hear(text, {"wait": waited, "recognize": spent, "behind": behind})

    async def hear(self, text: str, spent: dict[str, float] | None = None) -> None:
        """Answer what was said, or typed when there is no `spent`."""
        cut, self._cut = self._cut, None
        if not text:  # a cough or a door, so go on where it broke in
            await self._send({"type": "nothing"})
            if cut:
                self._say(cut, {})
            return
        await self._stop_speaking()
        start = time.perf_counter()
        reply = await asyncio.to_thread(self.call.hear, text)
        timing = {**(spent or {}), "decide": time.perf_counter() - start}
        await self._send({"type": "heard", "text": text})
        self._say(reply, timing)

    # --- speaking -----------------------------------------------------------------------

    def _say(self, reply: Reply, timing: dict[str, float]) -> None:
        self._turns.assistant_speaks = True
        self._turns.patience = PATIENCE.get(self.call.asked, USUAL_PATIENCE)
        self.ended = bool(reply.end)
        self._reply = reply
        self._speaking = asyncio.create_task(self._speak(reply, timing))

    async def _speak(self, reply: Reply, timing: dict[str, float]) -> None:
        await self._send({"type": "reply", "text": reply.text, "state": self.state()})
        start = time.perf_counter()
        first = True
        for sentence in sentences(reply.text):
            sound = await asyncio.to_thread(self._pronounce, sentence)
            await self._send(sound)
            if first and timing:
                timing["voice"] = time.perf_counter() - start
                await self._send({"type": "timing", "seconds": timing})
            first = False
        await self._send({"type": "end", "why": reply.end} if reply.end else {"type": "said"})

    def _pronounce(self, sentence: str) -> bytes:
        sound = np.concatenate(list(self._models.voice(sentence)))
        return (np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes()

    async def _stop_speaking(self) -> None:
        """The caller interrupted: stop at once, as a polite person would."""
        if self._speaking and not self._speaking.done():
            self._speaking.cancel()
        if self._turns.assistant_speaks:
            self._turns.assistant_speaks = False
            await self._send({"type": "stop"})

    def played(self) -> None:
        """The other side has played everything it was sent."""
        self._turns.assistant_speaks = False

    # --- for the screen -----------------------------------------------------------------

    def state(self) -> dict:
        call = self.call
        return {
            "goal": call.goal,
            "asked": call.asked,
            "department": call.department,
            "day": call.day.isoformat() if call.day else None,
            "time": call.time.strftime("%H:%M") if call.time else None,
            "phone": call.phone,
        }


def sentences(text: str) -> list[str]:
    """Split after a full stop, but not inside "10 a.m."."""
    return [s for s in re.split(r"(?<=[।?!])\s+|(?<=[^.\s]{2}\.)\s+", text) if s.strip()]
