"""Whole calls with a synthetic caller: python -m eval.calls [clean|people|phone] [calls]

The caller has a goal (problem, day, time, number) and says it in one of several ways with
one of the other voices. The sound goes through the same steps as a real call: voice
detector, turn taking, recognition, dialogue. Like a person, the caller listens to the
read-back and corrects what is wrong. A call counts when the right appointment, and no
other, is in the database at the end.

"people" adds real recordings of other people talking, 10 dB below the caller. "phone"
keeps only what an old 8 kHz phone line carries.
"""

import random
import sys
import time
from datetime import datetime, timedelta

import numpy as np

from kotha.clinic import Clinic
from kotha.dialogue import FIRST_PART, Call
from kotha.hints import HINTS
from kotha.say import BANGLA, WEEKDAYS, say_date, say_time
from kotha.speech import FRAME, RATE, Recognizer, Voice, VoiceDetector, resample
from kotha.turns import PATIENCE, USUAL_PATIENCE, Turns
from kotha.understand import LanguageModel, understand

from .speech_data import clips

NOW = datetime(2026, 12, 26, 9, 0)
PROBLEMS = {
    "medicine": ["আমার তিন দিন ধরে জ্বর, ডাক্তার দেখাতে চাই", "কাশি, একটা সিরিয়াল লাগবে", "পেটে ব্যথা"],
    "heart": ["বুকের বাঁ পাশে মাঝে মাঝে ব্যথা করে", "হার্টের ডাক্তার দেখাবো", "আমার বুক ধড়ফড় করে"],
    "child": ["আমার বাচ্চার সর্দি লেগেছে", "শিশু ডাক্তারের একটা অ্যাপয়েন্টমেন্ট চাই", "ছোট মেয়েটার জ্বর"],
    "dental": ["দাঁতে খুব ব্যথা", "আমার মাড়ি ফুলে গেছে", "দাঁতের ডাক্তার দেখাবো"],
    "skin": ["সারা গায়ে চুলকানি", "আমার চুল পড়ে যাচ্ছে", "মুখে ব্রণ উঠেছে, ডাক্তার দেখাতে চাই"],
}  # fmt: skip


def say_number(phone: str, chance: random.Random) -> str:
    """Digit by digit, or with the last six digits in pairs."""
    single = [BANGLA[int(d)] for d in phone]
    if chance.random() < 0.6:
        return " ".join(single[:5]) + ", " + " ".join(single[5:])
    pairs = [int(phone[i : i + 2]) for i in (5, 7, 9)]
    if min(pairs) < 10:
        return " ".join(single)
    return " ".join(single[:5]) + ", " + " ".join(BANGLA[p] for p in pairs)


class Line:
    """The way a sentence takes from the caller's mouth to text."""

    def __init__(self, condition: str):
        self.condition = condition
        self.voice, self.detector, self.recognize = (
            Voice("bn"),
            VoiceDetector(),
            Recognizer("bn", threads=2),
        )
        self.others = np.concatenate([a for a, _ in clips(20)]) if condition == "people" else None
        self.spent: list[float] = []
        self.cut = 0

    def speak(self, text: str, speaker: int, pace: float, chance: random.Random) -> np.ndarray:
        """What arrives at the assistant when the caller says this."""
        sound = np.concatenate(list(self.voice(text, speaker, pace)))
        rate = self.voice.rate
        if self.condition == "phone":
            sound, rate = resample(low_pass(sound, rate, 3400), rate, 8000), 8000
        sound = resample(sound, rate)
        silence = np.zeros(RATE * 2, np.float32)
        sound = np.concatenate([silence[: RATE // 2], sound, silence])
        noise = np.random.default_rng(chance.randrange(1 << 30)).normal(0, 0.002, len(sound))
        if self.others is not None:
            at = chance.randrange(len(self.others) - len(sound))
            other = self.others[at : at + len(sound)]
            noise = noise + other * loudness(sound) / loudness(other) * 10 ** (-10 / 20)
        return (sound + noise).astype(np.float32)

    def hear(self, text: str, speaker: int, pace: float, asked: str, chance) -> list[str]:
        sound = self.speak(text, speaker, pace, chance)
        turns, heard = Turns(), []
        turns.patience = PATIENCE.get(asked, USUAL_PATIENCE)
        self.detector.reset()
        for i in range(0, len(sound) - FRAME, FRAME):
            frame = sound[i : i + FRAME]
            if turns.push(frame, self.detector(frame)) == "end":
                start = time.perf_counter()
                heard.append(self.recognize(turns.audio(), HINTS.get(asked, ())))
                self.spent.append(time.perf_counter() - start)
        self.cut += len(heard) > 1
        return [h for h in heard if h]


def loudness(sound: np.ndarray) -> float:
    """Average over the parts with sound, so pauses do not count."""
    return float(np.sqrt(np.mean(np.square(sound[np.abs(sound) > 0.01])))) or 1e-6


def low_pass(sound: np.ndarray, rate: int, limit: int) -> np.ndarray:
    spectrum = np.fft.rfft(sound)
    spectrum[np.fft.rfftfreq(len(sound), 1 / rate) > limit] = 0
    return np.fft.irfft(spectrum, len(sound)).astype(np.float32)


def one_call(line: Line, model, chance: random.Random, show: bool) -> tuple[bool, int]:
    clinic = Clinic()
    department = chance.choice(list(PROBLEMS))
    days = [NOW.date() + timedelta(days=i) for i in range(1, 7)]
    day = chance.choice([d for d in days if clinic.slots(department, d)])
    slot = chance.choice(clinic.slots(department, day))
    phone = f"01{chance.choice('3456789')}{chance.randrange(10**8):08d}"
    speaker, pace = chance.choice([s for s in range(16) if s != 9]), chance.uniform(0.85, 1.15)

    ahead = (day - NOW.date()).days
    day_text = {1: "আগামীকাল", 2: "পরশু"}.get(ahead) if chance.random() < 0.5 else None
    day_text = day_text or WEEKDAYS["bn"][day.weekday()]
    time_text = say_time(slot, "bn")
    if chance.random() < 0.5:
        time_text = time_text.split(" ", 1)[1] + "য়"
    problems = chance.sample(PROBLEMS[department], 3)  # said in other words when not understood
    number = say_number(phone, chance)

    call = Call(
        clinic, "bn", lambda t, asked, today: understand(t, asked, today, model), lambda: NOW
    )
    lines = 0
    while lines < 16:
        problem = problems[lines % 3]
        if call.asked == "confirm":
            wrong = [
                text
                for got, want, text in (
                    (call.department, department, problem),
                    (call.day, day, say_date(day, NOW.date(), "bn")),
                    (call.time, slot, say_time(slot, "bn")),
                    (call.phone, phone, f"নম্বরটা {number}"),
                )
                if got != want
            ]
            text = f"না, {wrong[0]}" if wrong else chance.choice(["হ্যাঁ", "জি, ঠিক আছে", "হ্যাঁ, করেন"])
        else:
            digits = number
            if call.phone or call.in_parts:  # the assistant asked for a part of it
                part = phone[len(call.phone) :] if call.phone else phone[:FIRST_PART]
                digits = " ".join(BANGLA[int(d)] for d in part)
            text = {
                "": problem, "department": problem, "day": day_text, "time": time_text,
                "phone": digits, "change": "নম্বরটা", "more": "না, ধন্যবাদ",
            }[call.asked]  # fmt: skip
        lines += 1
        end = ""
        for heard in line.hear(text, speaker, pace, call.asked, chance):
            asked, reply = call.asked, call.hear(heard)
            end = end or reply.end
            if show:
                print(f"  [{asked}] {text} -> {heard}\n      {reply.text}")
        if end:
            break
    kept = [(a.department, a.starts_at, a.phone) for a in clinic.upcoming(NOW)]
    good = kept == [(department, datetime.combine(day, slot), phone)]
    if show:
        print("  ", "RIGHT" if good else f"WRONG {kept}, wanted {department} {day} {slot} {phone}")
    return good, lines


if __name__ == "__main__":
    options = [a for a in sys.argv[1:] if not a.startswith("--")]
    condition = options[0] if options else "clean"
    count = int(options[1]) if len(options) > 1 else 30
    line, model = Line(condition), LanguageModel.from_environment()
    results = [
        one_call(line, model, random.Random(seed), "--show" in sys.argv) for seed in range(count)
    ]
    good = [lines for right, lines in results if right]
    print(
        f"{condition}: {len(good)}/{count} calls booked the right appointment, "
        f"{np.mean(good):.1f} turns each (6 is the fewest); "
        f"recognition {np.median(line.spent):.2f} s, sentences cut in two {line.cut}"
    )
