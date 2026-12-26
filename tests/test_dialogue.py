from datetime import date, datetime, time

import pytest

from kotha.clinic import Clinic
from kotha.dialogue import Call

NOW = datetime(2026, 12, 26, 9, 0)  # a Saturday
SUNDAY = date(2026, 12, 27)
PHONE = "শূন্য এক সাত এক দুই তিন চার পাঁচ ছয় সাত আট"


@pytest.fixture
def clinic():
    return Clinic()


def talk(clinic, *lines, language="bn"):
    call = Call(clinic, language, now=lambda: NOW)
    replies = [call.hear(line) for line in lines]
    return call, replies


def booked(clinic):
    return [(a.department, a.starts_at, a.phone) for a in clinic.upcoming(NOW)]


def test_a_whole_booking(clinic):
    call, replies = talk(clinic, "আমার জ্বর", "কালকে", "সকাল সাড়ে দশটায়", PHONE)
    assert call.asked == "confirm"
    assert booked(clinic) == []  # nothing is saved before the yes
    assert "সাড়ে দশটা" in replies[-1].text and "শূন্য এক সাত" in replies[-1].text
    assert "বুক হয়ে গেছে" in call.hear("হ্যাঁ").text
    assert booked(clinic) == [("medicine", datetime(2026, 12, 27, 10, 30), "01712345678")]


def test_everything_in_one_sentence(clinic):
    call, _ = talk(
        clinic,
        "I have a toothache, can I come on Monday at five pm, "
        "my number is zero one seven one two three four five six seven eight",
        language="en",
    )
    assert call.asked == "confirm"


def test_changing_your_mind_at_the_end(clinic):
    call, _ = talk(clinic, "জ্বর", "কালকে সকাল দশটায়", PHONE, "না সাড়ে এগারোটায় করেন")
    assert (call.asked, call.time) == ("confirm", time(11, 30))
    call.hear("হ্যাঁ")
    assert booked(clinic)[0][1] == datetime(2026, 12, 27, 11, 30)


def test_no_then_what_to_change(clinic):
    call, _ = talk(clinic, "জ্বর", "কালকে সকাল দশটায়", PHONE, "না")
    assert call.asked == "change"
    call.hear("সময়টা")
    assert call.asked == "time" and call.day == SUNDAY


def test_the_end_of_a_number_can_be_corrected(clinic):
    call, _ = talk(clinic, "জ্বর", "কালকে সকাল দশটায়", PHONE, "না শেষে হবে নয় নয়")
    assert call.phone == "01712345699"


def test_a_number_in_pieces(clinic):
    call, replies = talk(clinic, "জ্বর", "কালকে সকাল দশটায়", "শূন্য এক সাত এক দুই", "তিন চার পাঁচ ছয় সাত আট")
    assert "তারপর" in replies[2].text
    assert call.phone == "01712345678"


def test_a_misheard_number_is_asked_for_in_two_parts(clinic):
    call, replies = talk(
        clinic,
        "জ্বর",
        "কালকে সকাল দশটায়",
        "শূন্য এক সাত এক দুই তিন চার পাঁচ ছয়",  # nine digits: something was lost
        "শূন্য এক সাত এক দুই",
        "তিন চার পাঁচ ছয় সাত",  # one lost again; the first part stays
        "তিন চার পাঁচ ছয় সাত আট",
    )
    assert "প্রথম পাঁচটা" in replies[2].text
    assert "শূন্য এক সাত, এক দুই। এবার শেষ ছয়টা" in replies[3].text
    assert "শুনতে পাইনি" in replies[4].text and "শেষ ছয়টা" in replies[4].text
    assert (call.asked, call.phone) == ("confirm", "01712345678")


def test_a_number_that_cannot_be_a_mobile(clinic):
    call, replies = talk(clinic, "জ্বর", "কালকে সকাল দশটায়", "নয় নয় সাত এক দুই তিন")
    assert "শুনতে পাইনি" in replies[-1].text
    assert call.phone == ""


def test_a_day_the_doctor_is_away(clinic):
    call, replies = talk(clinic, "হার্টের ডাক্তার", "সোমবার")
    assert "বসেন না" in replies[-1].text
    assert call.asked == "day" and call.day is None


def test_a_taken_time_offers_the_nearest(clinic):
    clinic.book("medicine", datetime(2026, 12, 27, 10, 30), "01800000000", NOW)
    call, replies = talk(clinic, "জ্বর", "কালকে সকাল সাড়ে দশটায়")
    assert "খালি নেই" in replies[-1].text
    assert "সকাল দশটা আর সকাল এগারোটা" in replies[-1].text
    assert call.time is None


def test_someone_else_was_faster(clinic):
    call, _ = talk(clinic, "জ্বর", "কালকে সকাল দশটায়", PHONE)
    clinic.book("medicine", datetime(2026, 12, 27, 10, 0), "01800000000", NOW)
    reply = call.hear("হ্যাঁ")
    assert "খালি নেই" in reply.text or "নিয়ে নিয়েছেন" in reply.text
    assert len(booked(clinic)) == 1


def test_a_question_in_between_does_not_confirm(clinic):
    call, _ = talk(clinic, "জ্বর", "কালকে সকাল দশটায়", PHONE)
    reply = call.hear("আচ্ছা ভিজিট কত")
    assert "আটশো টাকা" in reply.text
    assert call.asked == "confirm" and booked(clinic) == []


@pytest.mark.parametrize("question", ["ভিজিট কত টাকা", "হার্টের ডাক্তারের ভিজিট কত"])
def test_a_question_does_not_change_the_doctor(clinic, question):
    call, _ = talk(clinic, "জ্বর", "কালকে", question)
    assert (call.department, call.asked) == ("medicine", "time")


def test_a_change_with_a_yes_is_read_back_before_booking(clinic):
    call, _ = talk(clinic, "জ্বর", "কালকে", "সাড়ে দশটা", "01712345678")
    assert call.asked == "confirm"
    call.hear("সাড়ে এগারোটায় করেন")
    assert call.asked == "confirm"
    assert not clinic.upcoming(call._now())
    call.hear("হ্যাঁ")
    assert [a.starts_at.strftime("%H:%M") for a in clinic.upcoming(call._now())] == ["11:30"]


def test_cancelling_needs_number_and_day(clinic):
    clinic.book("medicine", datetime(2026, 12, 27, 10, 30), "01712345678", NOW)
    call, replies = talk(clinic, "অ্যাপয়েন্টমেন্ট বাতিল করব", PHONE)
    assert "সাড়ে দশটা" not in replies[-1].text  # the time is not told for a number alone
    call.hear("কালকের")
    assert call.asked == "confirm" and len(booked(clinic)) == 1
    call.hear("হ্যাঁ")
    assert booked(clinic) == []


def test_keeping_the_appointment_after_all(clinic):
    clinic.book("medicine", datetime(2026, 12, 27, 10, 30), "01712345678", NOW)
    talk(clinic, "বাতিল করব", PHONE, "কালকের", "না")
    assert len(booked(clinic)) == 1


def test_an_emergency_goes_first(clinic):
    call, replies = talk(clinic, "আমার বাবা অজ্ঞান হয়ে গেছে ডাক্তার দেখাবো")
    assert "নয় নয় নয়" in replies[0].text
    assert call.goal == ""


def test_a_person_takes_over_after_three_misses(clinic):
    _, replies = talk(clinic, "জ্বর", "টেবিল", "চেয়ার", "জানালা")
    assert [r.end for r in replies] == ["", "", "", "handoff"]


def test_silence_ends_the_call(clinic):
    call, _ = talk(clinic)
    assert [call.silence().end for _ in range(3)] == ["", "", "goodbye"]


def test_yes_and_goodbye_together(clinic):
    call, _ = talk(clinic, "জ্বর", "কালকে সকাল দশটায়", PHONE)
    assert call.hear("জি করেন আর কিছু লাগবে না আল্লাহ হাফেজ").end == "goodbye"
    assert len(booked(clinic)) == 1


def test_hanging_up_books_nothing(clinic):
    call, _ = talk(clinic, "জ্বর", "কালকে সকাল দশটায়", PHONE)
    reply = call.hear("লাগবে না রাখি")
    assert reply.end == "goodbye" and "বুক করিনি" in reply.text
    assert booked(clinic) == []
