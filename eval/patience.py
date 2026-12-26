"""How long to wait for more words: python -m eval.patience [clips]

People read a whole sentence aloud, with real pauses (FLEURS). Every "end" before the last
word would be the assistant interrupting them.
"""

import sys

import numpy as np

from kotha.speech import FRAME, RATE, VoiceDetector
from kotha.turns import Turns

from .speech_data import clips

if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    detector, chances = VoiceDetector(), []
    seconds = 0.0
    for audio, _ in clips(count):
        detector.reset()
        audio = np.concatenate([audio, np.zeros(2 * RATE, np.float32)])
        chances.append(
            [detector(audio[i : i + FRAME]) for i in range(0, len(audio) - FRAME, FRAME)]
        )
        seconds += len(audio) / RATE - 2
    print(f"{count} read sentences, {seconds / count:.0f} s each")
    empty = np.zeros(FRAME, np.float32)
    for patience in (0.3, 0.5, 0.65, 0.8, 1.1, 1.5):
        ends = []
        for sentence in chances:
            turns = Turns()
            turns.patience = patience
            ends.append(sum(turns.push(empty, chance) == "end" for chance in sentence))
        whole = sum(e == 1 for e in ends)
        early = sum(ends) - count
        print(f"wait {patience:.2f} s: {whole}/{count} left whole, {early} interruptions")
