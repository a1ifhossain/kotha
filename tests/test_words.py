from datetime import date, time

import pytest

from kotha.words import digits, find_date, find_time, fold, is_mobile, mobile_in

TODAY = date(2026, 12, 26)  # a Saturday


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("সাড়ে দশটায়", time(10, 30)),
        ("সকাল এগারোটায় আসব", time(11)),
        ("সকাল এগারটায়", time(11)),
        ("বিকেল পাঁচটা", time(17)),
        ("পৌনে পাঁচটায়", time(16, 45)),
        ("সোয়া চারটায়", time(16, 15)),
        ("দুপুর একটা", time(13)),
        ("দেড়টায়", time(13, 30)),
        ("আড়াইটার দিকে", time(14, 30)),
        ("দশটা ত্রিশ মিনিটে", time(10, 30)),
        ("১০টা ৩০", time(10, 30)),
        ("বারোটায়", time(12)),
        ("চার টায়", time(16)),
        ("ten thirty in the morning", time(10, 30)),
        ("half past ten", time(10, 30)),
        ("quarter to five", time(16, 45)),
        ("at 4 pm", time(16)),
        ("4:30 pm", time(16, 30)),
        ("at eleven o'clock", time(11)),
        ("একটা অ্যাপয়েন্টমেন্ট লাগবে", None),
        ("I need one appointment", None),
        ("আমার নম্বর শূন্য এক সাত", None),
    ],
)
def test_times(said, expected):
    assert find_time(said) == expected


def test_a_bare_number_is_a_time_only_when_asked_for():
    assert find_time("একটা", expected=True) == time(13)
    assert find_time("four", expected=True) == time(16)
    assert find_time("four") is None


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("আজকে", date(2026, 12, 26)),
        ("কালকে সকালে", date(2026, 12, 27)),
        ("আগামীকাল", date(2026, 12, 27)),
        ("পরশু", date(2026, 12, 28)),
        ("সোমবারে", date(2026, 12, 28)),
        ("বৃহস্পতিবার", date(2026, 12, 31)),
        ("ত্রিশ তারিখে", date(2026, 12, 30)),
        ("৫ তারিখ", date(2027, 1, 5)),
        ("day after tomorrow", date(2026, 12, 28)),
        ("tomorrow morning", date(2026, 12, 27)),
        ("next Monday", date(2026, 12, 28)),
        ("on the 30th", date(2026, 12, 30)),
        ("twenty ninth", date(2026, 12, 29)),
        ("শুধু কথা", None),
    ],
)
def test_dates(said, expected):
    assert find_date(said, TODAY) == expected


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("শূন্য এক সাত এক দুই তিন চার পাঁচ ছয় সাত আট", "01712345678"),
        ("জিরো এক সাত ডাবল এক তেইশ পঁয়তাল্লিশ সাতষট্টি", "01711234567"),
        ("০১৭১২-৩৪৫৬৭৮", "01712345678"),
        ("zero one seven one two three four five six seven eight", "01712345678"),
        ("oh one eight double five one two three four five six", "01855123456"),
        ("oh one seven twenty three forty five sixty seven eighty nine", "01723456789"),
    ],
)
def test_phone_numbers(said, expected):
    assert digits(said) == expected
    assert is_mobile(expected)


def test_not_every_number_is_a_mobile():
    assert not is_mobile("0171234567")
    assert not is_mobile("01212345678")


def test_no_two_numbers_sound_the_same():
    from kotha.words import _BANGLA_NUMBERS, number

    assert [number(fold(w)) for w in _BANGLA_NUMBERS] == list(range(100))


def test_letters_that_sound_the_same():
    assert fold("সাড়ে") == fold("সারে")
    assert fold("শনিবার") == fold("সনিবার")
    assert fold("নয়") != fold("নজ")
    assert find_time("সারে দসটায়") == time(10, 30)


@pytest.mark.parametrize(
    ("heard", "number"),
    [
        ("শূন্য এক সাত চা নয় পাঁচ ছয় শূন্য তিন সাত পাঁচ", "01749560375"),
        ("শূন্য এক তিন নয় সাতু দুই আট শূন্য আট তিন শূন্য", "01397280830"),
        ("শূন্য এক চার দুই পাঁচ ছয় ষাট ছয় ছয় সাত চার", "01425676674"),
        ("সাত এক দুই তিন", ""),
        ("শূন্য এক দুই তিন চার পাঁচ ছয় সাত আট নয় শূন্য", ""),  # 012 is no mobile
    ],
)
def test_a_misheard_mobile_is_repaired(heard, number):
    assert mobile_in(heard) == number


def test_numbers_written_as_two_words():
    assert digits("উন পঞ্চাশ সাত চল্লিশ আট ত্রিশ") == "494738"
    assert digits("এক সাত আট") == "178"
