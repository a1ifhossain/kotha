"""Whose turn is it? Decides from the voice detector when a caller starts and stops talking.

Waiting longer makes the assistant slow, waiting less makes it interrupt. So a short pause
only gives a hint, "pause", which lets the recognition start early; the turn is over after a
longer one. Nobody says a phone number in one breath, so that question gets more patience.
"""

from collections import deque

import numpy as np

from .speech import FRAME, RATE

SECOND = RATE / FRAME  # frames in a second

SPEECH, SILENCE = 0.5, 0.35  # between the two, whatever it was before goes on
PATIENCE = {"phone": 1.1}
USUAL_PATIENCE = 0.65


def _frames(seconds: float) -> int:
    return round(seconds * SECOND)


class Turns:
    START = _frames(0.1)  # speech needed to begin a turn; a click is shorter
    INTERRUPT = _frames(0.25)  # and to interrupt the assistant, whose echo may leak in
    HINT = _frames(0.25)
    BEFORE = _frames(0.8)  # sound kept from before the start, or a short "না" goes missing
    LONGEST = _frames(20)

    def __init__(self):
        self.patience = USUAL_PATIENCE
        self.assistant_speaks = False
        self._recent: deque[np.ndarray] = deque(maxlen=self.BEFORE)
        self._clear()

    def _clear(self) -> None:
        self.talking = False
        self._frames: list[np.ndarray] = []
        self._loud = self.quiet = 0

    def audio(self) -> np.ndarray:
        return np.concatenate(self._frames)

    def push(self, frame: np.ndarray, chance: float) -> str:
        """Take one frame; returns "", "start", "pause", "resume" or "end".

        After "end", audio() still holds the turn until the next one starts.
        """
        speech = chance >= (SILENCE if self._loud else SPEECH)
        self._loud = self._loud + 1 if speech else 0
        if not self.talking:
            self._recent.append(frame)
            if self._loud < (self.INTERRUPT if self.assistant_speaks else self.START):
                return ""
            self._frames, self.quiet, self.talking = list(self._recent), 0, True
            self._recent.clear()
            return "start"

        self._frames.append(frame)
        if speech:
            paused, self.quiet = self.quiet >= self.HINT, 0
            return "resume" if paused else ""
        self.quiet += 1
        if self.quiet >= _frames(self.patience) or len(self._frames) >= self.LONGEST:
            self.talking, self._loud = False, 0
            return "end"
        return "pause" if self.quiet == self.HINT else ""
