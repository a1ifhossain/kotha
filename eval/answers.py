"""Single spoken answers: python -m eval.answers <clean|people|phone> [strength] [seed]

Shows what telling the recogniser which words to expect (kotha/hints.py) is worth. Strength
0 means no hints. The strength was chosen on other answers than the ones made here.
"""

import json
import random
import sys
from collections import Counter
from datetime import timedelta
from pathlib import Path

import kotha.speech
from kotha.hints import HINTS
from kotha.say import WEEKDAYS, say_date, say_time
from kotha.understand import by_rules

from .calls import NOW, Line, say_number
from .problems import label

YES, NO = ("হ্যাঁ", "জি, ঠিক আছে", "হ্যাঁ, করেন", "জি করেন"), ("না", "জি না", "না, ভুল হয়েছে")


def problems() -> list[tuple[str, str]]:
    """Unseen descriptions that the rules understand when they are typed."""
    lines = (Path(__file__).parent / "problems.jsonl").read_text(encoding="utf-8").splitlines()
    texts = [row["text"] for row in map(json.loads, lines) if row["language"] == "bn"]
    known = [(text, label(by_rules(text, "", NOW.date()))) for text in texts]
    return [(text, name) for text, name in known if name != "nothing"]


def one_answer(kind: str, chance: random.Random):
    """(text to say, what should be understood)"""
    if kind == "problem":
        return chance.choice(PROBLEMS)
    if kind == "day":
        day = NOW.date() + timedelta(days=chance.randrange(1, 7))
        name = WEEKDAYS["bn"][day.weekday()]
        return chance.choice([name, f"{name} আসব", say_date(day, NOW.date(), "bn")]), day
    if kind == "time":
        slot = (NOW + timedelta(minutes=30 * chance.randrange(22))).time()
        text = say_time(slot, "bn")
        return (text if chance.random() < 0.4 else text.split(" ", 1)[1] + "য়"), slot
    if kind == "phone":
        phone = f"01{chance.choice('3456789')}{chance.randrange(10**8):08d}"
        return say_number(phone, chance), phone
    yes = chance.random() < 0.5
    return chance.choice(YES if yes else NO), yes


def understood(kind: str, text: str):
    if kind == "problem":
        return label(by_rules(text, "", NOW.date()))
    heard = by_rules(text, kind, NOW.date())
    return {"day": heard.day, "time": heard.time, "phone": heard.digits, "confirm": heard.yes}[kind]


PROBLEMS = problems()
KINDS = ("problem", "day", "time", "phone", "confirm")
EACH = 20

if __name__ == "__main__":
    options = [a for a in sys.argv[1:] if not a.startswith("--")]
    condition = options[0] if options else "clean"
    strength = float(options[1]) if len(options) > 1 else kotha.speech.HINT_STRENGTH
    chance = random.Random(int(options[2]) if len(options) > 2 else 1)
    kotha.speech.HINT_STRENGTH = strength or 1.0
    line, right = Line(condition), Counter()
    for kind in KINDS * EACH:
        text, wanted = one_answer(kind, chance)
        speaker = chance.choice([s for s in range(16) if s != 9])
        sound = line.speak(text, speaker, chance.uniform(0.85, 1.15), chance)
        asked = {"problem": ""}.get(kind, kind)
        heard = line.recognize(sound[4000:-24000], HINTS.get(asked, ()) if strength else ())
        good = understood(kind, heard) == wanted
        right[kind] += good
        if not good and "--show" in sys.argv:
            print(f"  {kind}: {text} -> {heard}")
    scores = ", ".join(f"{kind} {right[kind]}/{EACH}" for kind in KINDS)
    print(f"{condition}, hints {strength:g}: {scores}")
