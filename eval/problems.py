"""Problems in a caller's own words: which department, or an emergency?

python -m eval.problems           rules alone
python -m eval.problems --model   also the language model alone and both together
Add --odd or --even for one half of the file, --show for the mistakes.

problems.jsonl was written by a language model that had not seen the rules or the prompt.
"""

import json
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import httpx

from kotha.understand import Heard, LanguageModel, by_rules, understand

TODAY = date(2026, 12, 26)


def label(heard: Heard) -> str:
    return "emergency" if heard.intent == "emergency" else heard.department or "nothing"


def report(name: str, rows: list[dict], given: list[str]) -> None:
    right, wrong, nothing, false_alarms = Counter(), 0, 0, 0
    for row, got in zip(rows, given, strict=True):
        right[row["expect"]] += got == row["expect"]
        nothing += got == "nothing"
        wrong += got not in ("nothing", row["expect"])
        false_alarms += got == "emergency" != row["expect"]
    emergencies = sum(row["expect"] == "emergency" for row in rows)
    print(
        f"{name:15} right {sum(right.values())}/{len(rows)}, wrong {wrong}, nothing {nothing}, "
        f"emergencies {right['emergency']}/{emergencies}, false alarms {false_alarms}"
    )


if __name__ == "__main__":
    lines = (Path(__file__).parent / "problems.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    if "--odd" in sys.argv:  # the half used for choosing rules, prompt and examples
        rows = rows[::2]
    elif "--even" in sys.argv:
        rows = rows[1::2]
    report("rules", rows, [label(by_rules(row["text"], "", TODAY)) for row in rows])
    if "--model" in sys.argv:
        model = LanguageModel.from_environment()
        if model is None:
            sys.exit("Set KOTHA_LLM_URL first.")
        model._client = httpx.Client(timeout=60)  # measure what it knows, not how fast it is
        read, spent = {}, []
        for row in rows:
            start = time.perf_counter()
            read[row["text"]] = model.read(row["text"])
            spent.append(time.perf_counter() - start)
        report("model", rows, [label(read[row["text"]]) for row in rows])
        model.read = read.get  # both together ask the same questions again
        both = [label(understand(row["text"], "", TODAY, model)) for row in rows]
        report("rules + model", rows, both)
        if "--show" in sys.argv:
            for row, got in zip(rows, both, strict=True):
                if got != row["expect"]:
                    print(f"  {row['id']} {row['expect']} -> {got}: {row['text']}")
        print(f"model: median {sorted(spent)[len(spent) // 2]:.2f} s, slowest {max(spent):.2f} s")
