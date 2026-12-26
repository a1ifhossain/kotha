"""One phone call: which question comes next, and when something is booked or cancelled.

The caller may answer in any order and change their mind. Whatever is still missing decides
the next question, so there is no script to fall out of. Nothing is written to the database
without a read-back and a clear yes.
"""

import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from .clinic import Appointment, Clinic
from .say import WEEKDAYS, join, say_date, say_money, say_phone, say_time
from .understand import Heard, understand
from .words import is_mobile

_REPLIES = tomllib.loads((Path(__file__).parent / "replies.toml").read_text(encoding="utf-8"))
_PARTS = {"morning": (0, 12), "afternoon": (12, 18), "evening": (18, 24)}
FIRST_PART = 5  # of the eleven digits, as in 01712-345678
_TRIES = 3  # the same question is not asked more often than this before a person takes over


@dataclass
class Reply:
    text: str
    end: str = ""  # "", "goodbye" or "handoff"


class Call:
    def __init__(
        self,
        clinic: Clinic,
        language: str = "bn",
        read: Callable[[str, str, date], Heard] = understand,
        now: Callable[[], datetime] = datetime.now,
    ):
        self.clinic, self.language = clinic, language
        self._read, self._now = read, now
        self.goal = ""  # "book" or "cancel"
        self.asked = ""  # what the last question was about
        self.misses = 0
        self._forget()

    def _forget(self) -> None:
        self.department: str | None = None
        self.day: date | None = None
        self.time: time | None = None
        self.part: str | None = None
        self.phone = ""
        self.in_parts = False  # the number is asked for in two parts
        self.misheard = False  # what was just said cannot be part of a mobile number
        self.found: Appointment | None = None

    # --- turns -------------------------------------------------------------------------

    def greet(self) -> Reply:
        return Reply(self._say("greet", clinic=self.clinic.settings["name"][self.language]))

    def hear(self, text: str) -> Reply:
        heard = self._read(text, self.asked, self._now().date())
        if heard.intent == "emergency":
            return Reply(self._say("emergency"))
        if heard.intent == "human":
            return Reply(self._say("handoff"), "handoff")
        leaving = heard.intent == "goodbye"
        if self.asked == "more" and (leaving or (heard.yes is False and heard.intent is None)):
            return Reply(self._say("goodbye"), "goodbye")
        if leaving and not heard.yes:
            first = [self._say("nothing_booked")] if self.goal == "book" else []
            return Reply(" ".join([*first, self._say("goodbye")]), "goodbye")
        if self.asked == "change" and (reply := self._change(text, heard)):
            return reply

        answer = self._answer(heard)
        if heard.intent == "cancel" and self.goal != "cancel":
            self._forget()
            self.goal = "cancel"
        elif not self.goal and (
            heard.intent == "book" or (heard.department and not answer) or heard.day or heard.time
        ):
            self.goal = "book"

        useful = self._take(heard) or heard.intent in ("book", "cancel")
        if answer:
            self.misses = 0
            return self._next([answer])
        if not useful and heard.yes is None:
            return self._not_understood()
        self.misses = 0
        reply = self._next([], heard.yes)
        if leaving and self.asked == "more":  # "yes, book it, that's all, bye"
            return Reply(f"{reply.text} {self._say('goodbye')}", "goodbye")
        return reply

    def silence(self) -> Reply:
        """The caller has said nothing for a while."""
        self.misses += 1
        if self.misses >= _TRIES:
            return Reply(self._say("goodbye"), "goodbye")
        return Reply(self._say("still_there"))

    def _not_understood(self) -> Reply:
        self.misses += 1
        if self.misses >= _TRIES:
            return Reply(self._say("handoff"), "handoff")
        example = f"example_{self.asked}"
        example = example if example in _REPLIES else "example_help"
        return Reply(f"{self._say('sorry')} {self._say(example)}")

    # --- taking in what was said ---------------------------------------------------------

    def _take(self, heard: Heard) -> bool:
        before = (self.department, self.day, self.time, self.part, self.phone)
        asking = heard.intent in ("fee", "hours", "doctors")  # a question changes no booking
        if heard.department and self.goal == "book" and not (asking and self.department):
            self.department = heard.department
        if heard.day:
            self.day = heard.day
        if heard.time:
            self.time, self.part = heard.time, None
        elif heard.part:
            self.time, self.part = None, heard.part
        if heard.digits:
            self._take_number(heard.digits, heard.ending)
        return before != (self.department, self.day, self.time, self.part, self.phone) or bool(
            heard.day or heard.time or heard.department or heard.digits
        )

    def _take_number(self, row: str, ending: bool) -> None:
        """Put a number together that is said at once or in pieces.

        A piece that cannot be right is not kept: after a wrong digit, everything joined to it
        is wrong too. From then on the number is asked for in two parts, which are heard better.
        """
        joined = self.phone + row
        piece = len(joined) == FIRST_PART if self.in_parts else len(joined) <= 7
        if ending and is_mobile(self.phone):
            self.phone = self.phone[: -len(row)] + row
        elif is_mobile(row) or is_mobile(self.phone):
            self.phone = row
        elif piece or is_mobile(joined):
            self.phone = joined
        else:
            self.in_parts = self.misheard = True
        if self.phone and not re.match("01[3-9]|01$|0$", self.phone[:3]):
            self.phone, self.in_parts, self.misheard = "", True, True

    def _change(self, text: str, heard: Heard) -> Reply | None:
        """After "what should I change?" the caller may name the thing without a new value."""
        if any((heard.department, heard.day, heard.time, heard.part, heard.digits)):
            return None
        named = {
            "department": ("সমস্যা", "ডাক্তার", "problem", "doctor"),
            "day": ("দিন", "তারিখ", "day", "date"),
            "time": ("সময়", "time"),
            "phone": ("নম্বর", "নাম্বার", "ফোন", "number", "phone"),
        }
        field = next((f for f, names in named.items() if any(n in text.lower() for n in names)), "")
        if not field:
            return None
        self.misses = 0
        setattr(self, field, "" if field == "phone" else None)
        if field == "department":
            self.day = self.time = None
        return self._next([])

    # --- side questions ----------------------------------------------------------------

    def _answer(self, heard: Heard) -> str:
        departments, settings = self.clinic.departments, self.clinic.settings
        about = heard.department or (self.department if self.goal else None)
        if heard.intent == "hours":
            opens, closes = (time.fromisoformat(t) for t in settings["open"])
            return self._say(
                "hours",
                opens=say_time(opens, self.language),
                closes=say_time(closes, self.language),
                closed=self._weekdays(settings["closed"]),
            )
        if heard.intent == "fee":
            if about:
                fee = say_money(departments[about]["fee"], self.language)
                return self._say("fee", doctor=self._doctor(about), fee=fee)
            fees = sorted(d["fee"] for d in departments.values())
            low, high = (say_money(f, self.language) for f in (fees[0], fees[-1]))
            return self._say("fees", low=low, high=high)
        if heard.intent == "doctors":
            if about:
                return self._say(
                    "doctor",
                    department=departments[about]["name"][self.language],
                    doctor=self._doctor(about),
                    days=self._weekdays(self.clinic.weekdays(about)),
                )
            names = [d["name"][self.language] for d in departments.values()]
            return self._say("departments", departments=join(names, self.language))
        return ""

    # --- what comes next ---------------------------------------------------------------

    def _next(self, first: list[str], yes: bool | None = None) -> Reply:
        if self.goal == "book":
            parts = self._book(first, yes)
        elif self.goal == "cancel":
            parts = self._cancel(first, yes)
        elif self.asked == "more" and not first:
            parts = [self._say("example_help")]
        else:
            self.asked = "more"
            parts = [*first, self._say("ask_more")]
        return Reply(" ".join(parts))

    def _ask(self, about: str, text: str) -> str:
        self.asked = about
        return text

    def _book(self, say: list[str], yes: bool | None) -> list[str]:
        now = self._now()
        if self.department is None:
            return [*say, self._ask("department", self._say("ask_department"))]
        doctor = self._doctor(self.department)

        if self.day and not (free := self.clinic.free(self.department, self.day, now)):
            say = [*say, self._why_not(self.day, now)]
            self.day = None
            nearest = self.clinic.next_free_day(self.department, now.date(), now)
            if nearest:
                say.append(self._say("next_day", day=self._day(nearest)))
        if self.day is None:
            days = self._weekdays(self.clinic.weekdays(self.department))
            return [*say, self._ask("day", self._say("ask_day", doctor=doctor, days=days))]

        if self.time and self.time not in free:
            say = [*say, self._say("not_free", time=say_time(self.time, self.language))]
            return [*say, self._offer(sorted(free, key=self._distance(self.time))[:2])]
        if self.time is None:
            first, last = _PARTS.get(self.part or "", (0, 24))
            wanted = [t for t in free if first <= t.hour < last] or free
            return [*say, self._offer([wanted[0], *wanted[len(wanted) // 2 :: 9][:1]])]

        if reply := self._phone_question():
            return [*say, reply]

        at = {
            "doctor": doctor,
            "day": self._day(self.day),
            "time": say_time(self.time, self.language),
        }
        # "Yes, but at half past eleven" is a new time, so it is read back like any other.
        if self.asked == "confirm" and yes and not say and self._unchanged():
            start = datetime.combine(self.day, self.time)
            if self.clinic.book(self.department, start, self.phone, now):
                self.goal = ""
                self._forget()
                return [self._say("booked", **at), self._ask("more", self._say("ask_more"))]
            return self._book([self._say("just_taken")], None)
        if self.asked == "confirm" and yes is False and self._unchanged():
            return [self._ask("change", self._say("ask_change"))]
        self._read_back = (self.department, self.day, self.time, self.phone)
        phone = say_phone(self.phone, self.language)
        return [*say, self._ask("confirm", self._say("confirm", phone=phone, **at))]

    def _unchanged(self) -> bool:
        return self._read_back == (self.department, self.day, self.time, self.phone)

    def _cancel(self, say: list[str], yes: bool | None) -> list[str]:
        now = self._now()
        if self.found and self.asked == "confirm" and yes is not None and not say:
            if yes:
                self.clinic.cancel(self.found, now)
            self.goal = ""
            self._forget()
            done = self._say("cancelled" if yes else "kept")
            return [done, self._ask("more", self._say("ask_more"))]
        if reply := self._phone_question():
            return [*say, reply]
        # The day is asked for as well, so that knowing someone's number is not enough to
        # hear when they are at the doctor's.
        if self.day is None:
            return [*say, self._ask("day", self._say("ask_cancel_day"))]
        self.found = self.clinic.find(self.phone, self.day, now)
        if self.found is None:
            self.goal = ""
            self._forget()
            return [*say, self._say("not_found"), self._ask("more", self._say("ask_more"))]
        return [
            *say,
            self._ask(
                "confirm",
                self._say(
                    "confirm_cancel",
                    day=self._day(self.found.starts_at.date()),
                    time=say_time(self.found.starts_at.time(), self.language),
                    doctor=self._doctor(self.found.department),
                ),
            ),
        ]

    def _phone_question(self) -> str:
        """What to ask about the number, or nothing when it is complete."""
        if is_mobile(self.phone):
            return ""
        first = f"{self._say('misheard')} " if self.misheard else ""
        self.misheard = False
        if self.phone:
            question = "ask_last_part" if self.in_parts else "ask_rest"
            question = self._say(question, digits=say_phone(self.phone, self.language))
        else:
            question = self._say("ask_first_part" if self.in_parts else "ask_phone")
        return self._ask("phone", first + question)

    # --- words ---------------------------------------------------------------------------

    def _say(self, name: str, **values: str) -> str:
        text = _REPLIES[name][self.language].format(**values)
        text = re.sub(r"\b[Oo]n (today|tomorrow),", r"\1,", text)
        return text.replace("..", ".")  # "at five p.m.."

    def _doctor(self, department: str) -> str:
        return self.clinic.departments[department]["doctor"][self.language]

    def _day(self, day: date) -> str:
        return say_date(day, self._now().date(), self.language)

    def _weekdays(self, days: list[int]) -> str:
        off = [day for day in range(7) if day not in days]
        if len(off) <= 2:  # shorter to listen to than five or six names
            return self._say("every_day_but", days=self._weekdays(off))
        names = join([WEEKDAYS[self.language][d] for d in days], self.language)
        return f"on {names}" if self.language == "en" and len(days) > 2 else names

    def _why_not(self, day: date, now: datetime) -> str:
        if (day - now.date()).days > self.clinic.settings["days_ahead"]:
            return self._say("too_far")
        if not self.clinic.slots(self.department, day):
            doctor = self._doctor(self.department)
            return self._say("not_that_day", day=self._day(day), doctor=doctor)
        return self._say("day_full", day=self._day(day))

    def _offer(self, times: list[time]) -> str:
        self.time = None
        names = join([say_time(t, self.language) for t in sorted(times)], self.language)
        return self._ask("time", self._say("ask_time", day=self._day(self.day), times=names))

    @staticmethod
    def _distance(wanted: time) -> Callable[[time], int]:
        return lambda t: abs((t.hour - wanted.hour) * 60 + t.minute - wanted.minute)
