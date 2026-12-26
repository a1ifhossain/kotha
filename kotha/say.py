"""Dates, times, money and phone numbers in words, so the voice reads them the way people do."""

from datetime import date, time

from .words import _BANGLA_NUMBERS as BANGLA
from .words import _ENGLISH_NUMBERS as ENGLISH

WEEKDAYS = {
    "bn": "সোমবার মঙ্গলবার বুধবার বৃহস্পতিবার শুক্রবার শনিবার রবিবার".split(),
    "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(),
}
MONTHS = {
    "bn": "জানুয়ারি ফেব্রুয়ারি মার্চ এপ্রিল মে জুন জুলাই আগস্ট সেপ্টেম্বর অক্টোবর নভেম্বর ডিসেম্বর".split(),
    "en": "January February March April May June July August September October November "
    "December".split(),
}
_FIRST_DAYS = ["পহেলা", "দোসরা", "তেসরা", "চৌঠা"]


def say_time(value: time, language: str) -> str:
    hour = value.hour % 12 or 12
    if language == "en":
        minutes = {0: "", 15: " fifteen", 30: " thirty", 45: " forty five"}[value.minute]
        return f"{ENGLISH[hour]}{minutes} {'a.m.' if value.hour < 12 else 'p.m.'}"
    part = (
        "সকাল" if value.hour < 12
        else "দুপুর" if value.hour < 15
        else "বিকেল" if value.hour < 18
        else "সন্ধ্যা" if value.hour < 20
        else "রাত"
    )  # fmt: skip
    if value.minute == 30 and hour in (1, 2):
        clock = {1: "দেড়টা", 2: "আড়াইটা"}[hour]
    elif value.minute == 45:
        clock = f"পৌনে {BANGLA[hour % 12 + 1]}টা"
    else:
        clock = {0: "", 15: "সোয়া ", 30: "সাড়ে "}[value.minute] + f"{BANGLA[hour]}টা"
    return f"{part} {clock}"


def say_date(day: date, today: date, language: str) -> str:
    weekday = WEEKDAYS[language][day.weekday()]
    month = MONTHS[language][day.month - 1]
    if language == "en":
        near = {0: "today, ", 1: "tomorrow, "}.get((day - today).days, "")
        ending = (
            "th" if 11 <= day.day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day.day % 10, "th")
        )
        return f"{near}{weekday}, {month} {day.day}{ending}"
    near = {0: "আজ ", 1: "আগামীকাল "}.get((day - today).days, "")
    if day.day <= 4:
        number = _FIRST_DAYS[day.day - 1]
    else:
        number = BANGLA[day.day] + ("ই" if day.day <= 18 else "ে")
    return f"{near}{weekday}, {number} {month}"


def say_phone(phone: str, language: str) -> str:
    """Digit by digit in short groups, as people read a number back."""
    names = BANGLA if language == "bn" else ENGLISH
    groups = (phone[:3], phone[3:7], phone[7:])
    return ", ".join(" ".join(names[int(d)] for d in group) for group in groups if group)


def say_money(taka: int, language: str) -> str:
    """Round amounts only, which is what fees are."""
    names = BANGLA if language == "bn" else ENGLISH
    if taka % 1000 == 0:
        return f"{names[taka // 1000]} {'হাজার টাকা' if language == 'bn' else 'thousand taka'}"
    if language == "bn":
        return f"{names[taka // 100]}শো টাকা"
    return f"{names[taka // 100]} hundred taka"


def join(items: list[str], language: str, last: str = "") -> str:
    last = last or {"bn": "আর", "en": "and"}[language]
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {last} {items[-1]}"
