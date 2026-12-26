"""Numbers, dates and times as people say them, in Bangla and English.

Speech recognition writes words, not digits: "সাড়ে দশটায়", "half past ten", "শূন্য এক সাত
ডাবল এক". Everything here is plain code, because a wrong hour or digit is a wrong booking.
"""

import re
import unicodedata
from datetime import date, time, timedelta

_BANGLA_NUMBERS = """শূন্য এক দুই তিন চার পাঁচ ছয় সাত আট নয় দশ এগারো বারো তেরো চৌদ্দ পনেরো ষোলো
সতেরো আঠারো উনিশ বিশ একুশ বাইশ তেইশ চব্বিশ পঁচিশ ছাব্বিশ সাতাশ আটাশ ঊনত্রিশ ত্রিশ একত্রিশ বত্রিশ তেত্রিশ
চৌত্রিশ পঁয়ত্রিশ ছত্রিশ সাঁইত্রিশ আটত্রিশ ঊনচল্লিশ চল্লিশ একচল্লিশ বিয়াল্লিশ তেতাল্লিশ চুয়াল্লিশ পঁয়তাল্লিশ
ছেচল্লিশ সাতচল্লিশ আটচল্লিশ ঊনপঞ্চাশ পঞ্চাশ একান্ন বায়ান্ন তিপ্পান্ন চুয়ান্ন পঞ্চান্ন ছাপ্পান্ন সাতান্ন আটান্ন
ঊনষাট ষাট একষট্টি বাষট্টি তেষট্টি চৌষট্টি পঁয়ষট্টি ছেষট্টি সাতষট্টি আটষট্টি ঊনসত্তর সত্তর একাত্তর বাহাত্তর
তিয়াত্তর চুয়াত্তর পঁচাত্তর ছিয়াত্তর সাতাত্তর আটাত্তর ঊনআশি আশি একাশি বিরাশি তিরাশি চুরাশি পঁচাশি ছিয়াশি
সাতাশি আটাশি ঊননব্বই নব্বই একানব্বই বিরানব্বই তিরানব্বই চুরানব্বই পঁচানব্বই ছিয়ানব্বই সাতানব্বই আটানব্বই
নিরানব্বই""".split()
_ENGLISH_NUMBERS = """zero one two three four five six seven eight nine ten eleven twelve thirteen
fourteen fifteen sixteen seventeen eighteen nineteen twenty""".split()
_ENGLISH_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
                 "seventy": 70, "eighty": 80, "ninety": 90}  # fmt: skip
_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_WORD = re.compile(r"\d+|[\u0980-\u09ff]+|[a-z]+")


# Bangla has letters that sound the same today, so people and models mix them up:
# "সাড়ে" is also written "সারে", "শনিবার" also "সনিবার".
_SAME_SOUND = str.maketrans(
    {"ঊ": "উ", "ঈ": "ই", "ী": "ি", "ূ": "ু", "ণ": "ন", "শ": "স", "ষ": "স", "ঁ": "", "ঃ": ""}
)


def fold(text: str) -> str:
    """One spelling for words that sound the same."""
    text = unicodedata.normalize("NFC", text.lower()).translate(_DIGITS)
    text = re.sub("[\u200b-\u200d]", "", text)
    # NFC writes ড় ঢ় য় as a letter and a dot, so the dot has to be read before the letter.
    text = re.sub("[ডঢ]\u09bc", "র", text)
    return re.sub("য(?!\u09bc)", "জ", text).translate(_SAME_SOUND)


def words(text: str) -> list[str]:
    return _WORD.findall(_SPLIT.sub(lambda m: _JOINED[m[1]] + m[2], fold(text)))


# Recognition sometimes writes one number as two words: "উন পঞ্চাশ" for 49, "সাত চল্লিশ" for 47.
_JOINED = {"উন": "উন", "এক": "এক", "সাত": "সাত", "আট": "আট", "আটর": "আট", "আটো": "আট"}
_SPLIT = re.compile(r"(?<!\S)(?:(?=উন |\S+ চল্লিস|আট\S* ত্রিস)(উন|এক|সাত|আটর|আটো|আট) )(\S+)")


_NUMBER = {fold(w): n for n, w in enumerate(_BANGLA_NUMBERS)}
_NUMBER |= {w.removesuffix("ো"): n for w, n in list(_NUMBER.items()) if w.endswith("ো")}
_NUMBER |= {fold(w): n for w, n in {"চোদ্দ": 14, "ছ": 6, "কুড়ি": 20, "তিরিশ": 30, "জিরো": 0}.items()}
_NUMBER |= {w: n for n, w in enumerate(_ENGLISH_NUMBERS)} | _ENGLISH_TENS | {"oh": 0, "o": 0}
_ORDINAL = {
    f"{w}{s}": n for w, n in {"four": 4, "six": 6, "seven": 7, "ten": 10}.items() for s in ("th",)
} | {"first": 1, "second": 2, "third": 3, "fifth": 5, "eighth": 8, "ninth": 9, "twelfth": 12}


def number(word: str) -> int | None:
    if word.isdigit():
        return int(word)
    return _NUMBER.get(word)


# --- phone numbers ---------------------------------------------------------------------

_REPEAT = {"double": 2, fold("ডাবল"): 2, fold("ডবল"): 2, "triple": 3, fold("ট্রিপল"): 3}


_FILLER = {fold(w) for w in "উম আ আর তারপর এরপর um uh and then".split()}


def digits(text: str) -> str:
    """The longest row of digits in a sentence, as in a phone number read aloud."""
    return split_digits(text)[0]


def split_digits(text: str) -> tuple[str, str]:
    """The longest row of digits, and the sentence without it.

    Pairs are common ("তেইশ", "twenty three"), so a two-digit number gives two digits.
    """
    said = words(text)
    best, best_span = "", (0, 0)
    start = 0
    while start < len(said):
        result, times, tens, end = "", 1, False, start
        for i in range(start, len(said)):
            word, value = said[i], number(said[i])
            if word in _REPEAT:
                times = _REPEAT[word]
            elif value is None:
                following = said[i + 1] if i + 1 < len(said) else ""
                if not (word in _FILLER and result and number(following) is not None):
                    break
            elif tens and word in _ENGLISH_NUMBERS and 0 < value < 10:
                result = result[:-1] + str(value)  # "twenty three" is 23 and not 203
            else:
                result += (word if word.isdigit() else str(value)) * times
                times = 1
            tens = word in _ENGLISH_TENS
            end = i + 1
        if len(result) > len(best):
            best, best_span = result, (start, end)
        start = max(end, start + 1)
    return best, " ".join(said[: best_span[0]] + said[best_span[1] :])


# Digits that are misheard as each other's number, and what else a word may have been.
_MISHEARD = {fold("ষাট"): ("7", "8"), fold("হাত"): ("7", "8"), fold("চাঁদ"): ("4",)}


def mobile_in(text: str) -> str:
    """The most likely mobile number in a sentence that nearly holds one, or "".

    It must have eleven digits and start with 013 to 019. That is enough to repair a misheard
    digit or two; the caller still hears the number and can say no.
    """
    best = {"": 0.0}  # digits so far -> how much had to be changed for them
    for word in words(text):
        options = _digit_options(word)
        after: dict[str, float] = {}
        for so_far, cost in best.items():
            for more, extra in options:
                new = so_far + more
                if len(new) <= 11 and re.match(r"(0(1([3-9]|$)|$)|$)", new):
                    after[new] = min(after.get(new, 99), cost + extra)
        best = dict(sorted(after.items(), key=lambda item: item[1])[:60])
    whole = sorted((cost, number) for number, cost in best.items() if len(number) == 11)
    return whole[0][1] if whole and whole[0][0] <= 2.5 else ""


def _digit_options(word: str) -> list[tuple[str, float]]:
    value = number(word)
    if value is not None:
        given = word if word.isdigit() else str(value)
        return [(given, 0), *((d, 1) for d in _MISHEARD.get(word, ())), ("", 2)]
    close = [(d, 1) for d in _MISHEARD.get(word, ())]
    close += [
        (str(n), 1 if distance == 1 else 1.5)
        for name, n in _NUMBER.items()
        if (distance := edits(name, word)) == 1 or (distance == 2 and len(name) >= 5)
    ]
    return [*close, ("", 0.5 if word in _FILLER else 1)]


def edits(one: str, other: str) -> int:
    """How many letters to change, add or remove to get from one word to the other."""
    row = list(range(len(other) + 1))
    for i, a in enumerate(one, 1):
        before, row[0] = row[0], i
        for j, b in enumerate(other, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (a != b))
    return row[-1]


def is_mobile(value: str) -> bool:
    return re.fullmatch(r"01[3-9]\d{8}", value) is not None


# --- dates -----------------------------------------------------------------------------

_DAYS = {
    0: "সোমবার monday mon", 1: "মঙ্গলবার tuesday tue", 2: "বুধবার wednesday wed",
    3: "বৃহস্পতিবার বিষ্যুদবার thursday thu", 4: "শুক্রবার friday fri", 5: "শনিবার saturday sat",
    6: "রবিবার রোববার sunday sun",
}  # fmt: skip
_WEEKDAY = {fold(w): n for n, names in _DAYS.items() for w in names.split()}
_NEAR = {fold(w): n for n, names in {
    0: "আজ আজকে আজকেই আজকা আইজ আইজকা আইজকে today",
    1: "কাল কালকে কালকেই কালকা কাইল কাইলকা কাইলকে আগামীকাল আগামীকালকে tomorrow", 2: "পরশু পরশুদিন",
}.items() for w in names.split()}  # fmt: skip
_MONTHS = {}
for _n, _names in enumerate(
    """জানুয়ারি january jan|ফেব্রুয়ারি february feb|মার্চ march|এপ্রিল april|মে may|জুন june|জুলাই july|
    আগস্ট august|সেপ্টেম্বর september|অক্টোবর october|নভেম্বর november|ডিসেম্বর december""".split("|"), 1
):  # fmt: skip
    _MONTHS |= {fold(w): _n for w in _names.split()}
# The old way to say days of the month: পহেলা, দোসরা, পাঁচই, আটাশে.
_DAY_NAMES = {fold(w): n for n, w in enumerate("পহেলা দোসরা তেসরা চৌঠা".split(), 1)}
_DAY_NAMES |= {fold(w) + ("ই" if n <= 18 else fold("ে")): n
               for n, w in enumerate(_BANGLA_NUMBERS) if 5 <= n <= 31}  # fmt: skip
_CASE = tuple(fold(w) for w in ("ের", "এর", "ে", "র"))


def _look_up(word: str, table: dict[str, int]) -> int | None:
    """Find a word with or without a Bangla case ending: সোমবার, সোমবারে, সোমবারের."""
    if word in table:
        return table[word]
    return next((table[word.removesuffix(e)] for e in _CASE if word.removesuffix(e) in table), None)


def find_date(text: str, today: date, expected: bool = False) -> date | None:
    """A day. `expected` is true right after asking for one, when a bare "আটাশ" is a day."""
    said = words(text)
    for i, word in enumerate(said):
        day = _day_of_month(said, i)
        month = _MONTHS.get(said[i + 1]) if i + 1 < len(said) else None
        if month is None and i and word not in _DAY_NAMES:
            month = _MONTHS.get(said[i - 1])  # "December 28th", "december twenty eighth"
            if month is None and i > 1 and number(said[i - 1]) in (20, 30):
                month = _MONTHS.get(said[i - 2])
        if day is None and month:
            day = number(word)
        if day and 1 <= day <= 31:
            return _next_day_of_month(day, month, today)
    if "day after tomorrow" in " ".join(said):
        return today + timedelta(days=2)
    for word in said:
        if (days := _look_up(word, _NEAR)) is not None:
            return today + timedelta(days=days)
    for word in said:
        if (weekday := _look_up(word, _WEEKDAY)) is not None:
            return today + timedelta(days=(weekday - today.weekday()) % 7)
    if expected and len(said) <= 3 and find_time(text) is None:
        bare = [n for w in said if (n := number(w))]
        if len(bare) == 1 and bare[0] <= 31:
            return _next_day_of_month(bare[0], None, today)
    return None


def _day_of_month(said: list[str], i: int) -> int | None:
    """The day of the month when word `i` ends one: "ত্রিশ তারিখ", "28 th", "twenty ninth"."""
    word, before = said[i], said[i - 1] if i else ""
    if word.startswith(fold("তারিখ")) or word in ("st", "nd", "rd", "th"):
        return number(before)
    if word in _DAY_NAMES:
        return _DAY_NAMES[word]
    if word in _ORDINAL:
        tens = number(before)
        return _ORDINAL[word] + (tens if tens in (20, 30) else 0)
    return None


def _next_day_of_month(day: int, month: int | None, today: date) -> date | None:
    for ahead in range(366 if month else 62):
        candidate = today + timedelta(days=ahead)
        if candidate.day == day and month in (None, candidate.month):
            return candidate
    return None


# --- times -----------------------------------------------------------------------------

_PARTS = {
    fold(w): part
    for part, names in {
        "morning": "সকাল সকালে সকালের ভোর ভোরে morning mornings",
        "afternoon": "দুপুর দুপুরে দুপুরের বিকাল বিকালে বিকালের বিকেল বিকেলে বিকেলের afternoon "
        "afternoons noon",
        "evening": "সন্ধ্যা সন্ধ্যায় সন্ধ্যার রাত রাতে রাতের evening evenings night tonight",
    }.items()
    for w in names.split()
}
_CLOCK = tuple(fold(w) for w in ("টায়", "টার", "টাতে", "টা"))
_SHIFT = {fold("সাড়ে"): 30, fold("সোয়া"): 15, fold("পৌনে"): -15}
_WHOLE = {fold("দেড়"): (1, 30), fold("আড়াই"): (2, 30)}
# A number before one of these counts something else: "তিন দিন ধরে জ্বর", "পাঁচ তারিখ সকালে".
_COUNTED = re.compile(
    "|".join(fold(w) for w in "তারিখ দিন মাস বছর বার জন".split())
    + "|".join(["", *_MONTHS])
    + "|(days?|months?|years?|weeks?|times?|st|nd|rd|th)$"
)


_GREETING = re.compile("(good|সুভ) \\S+")


def find_part(text: str) -> str | None:
    """Which part of the day was named: "morning", "afternoon" or "evening"."""
    text = _GREETING.sub("", " ".join(words(text)))
    return next((_PARTS[w] for w in text.split() if w in _PARTS), None)


def find_time(text: str, expected: bool = False) -> time | None:
    """A clock time. `expected` is true right after asking for one, when a bare "একটা" or
    "four" is a time; elsewhere "একটা অ্যাপয়েন্টমেন্ট" just means "an appointment"."""
    folded = re.sub(r"\b([ap])\.?\s?m\b\.?", r"\1m", fold(text))
    said = words(re.sub(r"(\d)\s*[:.]\s*(\d\d)\b", r"\1 clock \2", folded))
    for i, word in enumerate(said):
        stem, marked = _without_clock(word)
        following = said[i + 1] if i + 1 < len(said) else ""
        before = said[i - 1] if i else ""
        minute = _minutes(said[i + 1 :])
        part = _part_near(said, i)
        marked = (
            marked
            or minute in (15, 30, 45)
            or following in (*_CLOCK, "clock", "o", "am", "pm")
            or before in _PARTS
            or (part is not None and following == "in")
        )
        if _COUNTED.match(following):
            continue
        if stem in _WHOLE and (marked or expected):
            hour, minute = _WHOLE[stem]
            return _clock(hour, minute, part)
        value = number(stem)
        if value is None or not 1 <= value <= 12:
            continue
        if before in _SHIFT:
            minutes = value * 60 + _SHIFT[before]
            return _clock(minutes // 60, minutes % 60, part)
        if before == "past" and i >= 2 and said[i - 2] in ("half", "quarter"):
            return _clock(value, 30 if said[i - 2] == "half" else 15, part)
        if before == "to" and i >= 2 and said[i - 2] == "quarter":
            return _clock(value - 1 or 12, 45, part)
        one = stem == fold("এক") and not (part or expected or minute or word.endswith(fold("টায়")))
        if one or not (marked or expected or before == "at"):
            continue
        return _clock(value, minute, part)
    return None


def _part_near(said: list[str], i: int) -> str | None:
    """Morning or evening for the hour at `i`: "am" or "pm" just after it, else a word anywhere."""
    for word in said[i + 1 : i + 5]:
        if word in ("am", "pm"):
            return {"am": "morning", "pm": "afternoon"}[word]
    return find_part(" ".join(said))


def _without_clock(word: str) -> tuple[str, bool]:
    for ending in _CLOCK:
        if word.endswith(ending) and len(word) > len(ending):
            return word.removesuffix(ending), True
    return word, False


def _minutes(rest: list[str]) -> int:
    """The minutes after an hour: "ten thirty", "দশটা ত্রিশ মিনিটে", "10:30"."""
    rest = [w for w in rest[:3] if w not in _CLOCK and w not in ("clock", "o")]
    value = number(rest[0]) if rest else None
    if value in (20, 40, 50) and len(rest) > 1 and number(rest[1]) == 5:
        value += 5
    return value if value in range(5, 60, 5) else 0


def _clock(hour: int, minute: int, part: str | None) -> time:
    hour %= 12
    # Without "morning" or "evening", people mean the hour at which a clinic is open.
    if part in ("afternoon", "evening") or (part is None and hour < 8):
        hour += 12
    return time(hour, minute)
