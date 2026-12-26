import numpy as np

from kotha.speech import FRAME
from kotha.turns import PATIENCE, SECOND, Turns


def push(turns, seconds, chance):
    """Feed one sound for a while and collect what happened."""
    frame = np.full(FRAME, chance, np.float32)
    return [e for _ in range(round(seconds * SECOND)) if (e := turns.push(frame, chance))]


def test_a_sentence():
    turns = Turns()
    assert push(turns, 1, 0.0) == []
    assert push(turns, 1, 0.9) == ["start"]
    assert push(turns, 1, 0.0) == ["pause", "end"]


def test_a_short_pause_does_not_end_the_turn():
    turns = Turns()
    push(turns, 1, 0.9)
    assert push(turns, 0.4, 0.0) == ["pause"]
    assert push(turns, 1, 0.9) == ["resume"]
    assert push(turns, 1, 0.0) == ["pause", "end"]


def test_a_click_is_not_speech():
    assert push(Turns(), 0.06, 0.95) == []


def test_the_first_letters_are_kept():
    turns = Turns()
    push(turns, 1, 0.1)
    push(turns, 1, 0.9)
    push(turns, 1, 0.0)
    before = np.count_nonzero(np.isclose(turns.audio(), 0.1)) / FRAME / SECOND
    assert 0.6 < before < 0.9


def test_a_phone_number_gets_more_patience():
    turns = Turns()
    turns.patience = PATIENCE["phone"]
    push(turns, 1, 0.9)
    assert push(turns, 0.9, 0.0) == ["pause"]
    assert push(turns, 0.5, 0.0) == ["end"]


def test_interrupting_takes_more_than_an_echo():
    turns = Turns()
    turns.assistant_speaks = True
    assert push(turns, 0.15, 0.9) == []
    push(turns, 0.2, 0.0)
    assert push(turns, 0.4, 0.9) == ["start"]
