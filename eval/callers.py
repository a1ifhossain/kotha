"""How often is a sentence understood completely? python -m eval.callers [--model] [--show]

callers.jsonl was written by a language model that had not seen the rules. The first run on
all of it is reported in the README; after that only the odd half was used to improve them.
"""

import json
import sys
import time
from datetime import date
from pathlib import Path

from kotha.understand import Heard, LanguageModel, understand

TODAY = date(2026, 12, 26)
ASKED = {"start": "", "date": "day"}


def label(expect: dict) -> dict:
    return {
        "intent": expect.get("intent"),
        "department": expect.get("department"),
        "day": expect.get("date"),
        "time": expect.get("time"),
        "part": expect.get("part"),
        "digits": expect.get("digits", ""),
        "yes": {"yes": True, "no": False, None: None}[expect.get("answer")],
    }


def result(heard: Heard) -> dict:
    return {
        "intent": heard.intent,
        "department": heard.department,
        "day": heard.day.isoformat() if heard.day else None,
        "time": heard.time.strftime("%H:%M") if heard.time else None,
        "part": heard.part,
        "digits": heard.digits,
        "yes": heard.yes,
    }


def wrong_fields(expected: dict, got: dict) -> list[str]:
    if expected["intent"] == "emergency":  # the assistant says to call 999 and nothing else counts
        return [] if got["intent"] == "emergency" else ["intent"]
    # A named problem starts a booking by itself, so "book" on top of it changes nothing.
    named = expected["department"] and {expected["intent"], got["intent"]} <= {None, "book"}
    return [k for k in expected if expected[k] != got[k] and not (k == "intent" and named)]


def load() -> list[dict]:
    lines = (Path(__file__).parent / "callers.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


if __name__ == "__main__":
    model = LanguageModel.from_environment() if "--model" in sys.argv else None
    if "--model" in sys.argv and model is None:
        sys.exit("Set KOTHA_LLM_URL first.")
    right = {"odd": [], "even": []}
    spent = []
    for number, row in enumerate(load(), 1):
        half = "odd" if number % 2 else "even"
        start = time.perf_counter()
        heard = understand(row["text"], ASKED.get(row["asked"], row["asked"]), TODAY, model)
        spent.append(time.perf_counter() - start)
        expected, got = label(row["expect"]), result(heard)
        wrong = wrong_fields(expected, got)
        right[half].append(not wrong)
        if wrong and "--show" in sys.argv and half == "odd":
            print(f"{row['id']} [{row['asked']}] {row['text']}")
            print("   ", {k: (expected[k], got[k]) for k in wrong})
    for half, results in right.items():
        print(f"{half}: {sum(results)}/{len(results)}")
    total = sum(map(sum, right.values()))
    print(f"all: {total}/160, slowest {max(spent) * 1000:.0f} ms")
