"""Words the recogniser should expect, given the question that was just asked.

"সাড়ে দশটা" after "which time?" is much more likely than words that merely sound like it. There
are no hints for the read-back on purpose: a hint can make the recogniser hear a word nobody
said, and a "হ্যাঁ" that nobody said would book an appointment. There are none for problems either:
people describe those in too many ways, and hints did not help there.
"""

from .say import BANGLA, MONTHS, WEEKDAYS

_HOURS = [f"{word}{ending}" for word in BANGLA[1:13] for ending in ("টা", "টায়")]

HINTS = {
    "day": [*WEEKDAYS["bn"], *MONTHS["bn"], "আগামীকাল", "কালকে", "পরশু", "আজকে", "তারিখ"],
    "time": [
        *"সকাল দুপুর বিকেল সন্ধ্যা রাত সাড়ে সোয়া পৌনে দেড়টা আড়াইটা".split(),
        *_HOURS,
        *(f"সাড়ে {hour}" for hour in _HOURS),
    ],
    "phone": [*BANGLA, "ডাবল"],
}
