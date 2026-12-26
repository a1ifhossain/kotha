"""What the assistant says must mean the same thing when it is heard again."""

from datetime import date, time, timedelta

import pytest

from kotha.say import say_date, say_money, say_phone, say_time
from kotha.words import digits, find_date, find_time

TODAY = date(2026, 12, 26)


@pytest.mark.parametrize("language", ["bn", "en"])
def test_every_time_comes_back(language):
    for quarter in range(8 * 4, 21 * 4):
        value = time(quarter // 4, quarter % 4 * 15)
        assert find_time(say_time(value, language)) == value, say_time(value, language)


@pytest.mark.parametrize("language", ["bn", "en"])
def test_every_day_comes_back(language):
    for ahead in range(300):
        day = TODAY + timedelta(days=ahead)
        assert find_date(say_date(day, TODAY, language), TODAY) == day


@pytest.mark.parametrize("language", ["bn", "en"])
def test_phone_numbers_come_back(language):
    assert digits(say_phone("01712345670", language)) == "01712345670"


def test_words_for_people():
    assert say_time(time(13, 30), "bn") == "দুপুর দেড়টা"
    assert say_time(time(16, 45), "bn") == "বিকেল পৌনে পাঁচটা"
    assert say_date(date(2027, 1, 1), TODAY, "bn") == "শুক্রবার, পহেলা জানুয়ারি"
    assert say_date(date(2026, 12, 27), TODAY, "en") == "tomorrow, Sunday, December 27th"
    assert say_money(1200, "bn") == "বারোশো টাকা"
    assert say_money(1000, "en") == "one thousand taka"
