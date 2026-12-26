import json
from datetime import date, time

import httpx
import pytest

from kotha.understand import Heard, LanguageModel, by_rules, understand

TODAY = date(2026, 12, 26)


def read(text, asked=""):
    return by_rules(text, asked, TODAY)


@pytest.mark.parametrize(
    ("said", "department"),
    [
        ("আমার বুকে খুব ব্যথা করে", "heart"),
        ("বাচ্চার জ্বর", "child"),  # the child decides, not the fever
        ("দাঁতের মাড়ি ফুলে গেছে", "dental"),
        ("my skin is itching", "skin"),
        ("I have had a fever for two days", "medicine"),
        ("আপনাদের ঠিকানা কোথায়", None),
        ("ভিজিট কত টাকা", None),  # "টাকা" is money, "টাক" is a bald patch
        ("দাদার জন্য ফোন করেছি", None),  # a grandfather, not ringworm
    ],
)
def test_departments(said, department):
    assert read(said).department == department


def test_a_long_word_may_have_one_wrong_letter():
    assert read("অ্যাপয়েন্টমেন্ট ক্যান্সেন করব").intent == "cancel"
    assert read("thirty first").department is None  # not "thirsty"


def test_the_last_word_counts():
    assert read("তিনটায় না সরি চারটায় দেন", "time").time == time(16)
    assert read("আজকে না ভাই সোমবারে আসি", "day").day == date(2026, 12, 28)
    assert read("not the morning I can come in the evening", "time").part == "evening"


@pytest.mark.parametrize(
    ("said", "yes"),
    [
        ("হ্যাঁ ঠিক আছে", True),
        ("yes please book it", True),
        ("জি না", False),
        ("না সময়টা বদলান সকাল দশটায় করেন", False),
        ("না ঠিক আছে", None),  # could be either, and a booking needs a clear yes
        ("হ্যাঁ মানে না", None),
        ("জি করেন আর কিছু লাগবে না", True),
        ("ডাক্তারের নাম কী আচ্ছা", None),
    ],
)
def test_yes_must_be_clear(said, yes):
    assert read(said, "confirm").yes is yes


def test_phone_digits():
    assert read("শূন্য এক সাত এক দুই", "phone").digits == "01712"
    ending = read("শেষের তিনটা হবে চার চার নয়", "phone")
    assert (ending.digits, ending.ending, ending.time) == ("449", True, None)
    assert read("সাড়ে পাঁচটায় করেন", "phone").time == time(17, 30)
    assert read("আমার বয়স পঞ্চাশ").digits == ""


def language_model(answer) -> LanguageModel:
    def handle(request):
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

    return LanguageModel("http://model", client=httpx.Client(transport=httpx.MockTransport(handle)))


def test_the_model_fills_in_what_rules_miss():
    model = language_model(json.dumps({"intent": "book", "department": "medicine"}))
    heard = understand("কেমন যেন লাগে সারাদিন", "", TODAY, model)
    assert (heard.intent, heard.department) == ("book", "medicine")


@pytest.mark.parametrize(
    "answer",
    [
        "I think it is the heart.",
        '{"intent": "book"',
        '["book"]',
        '{"intent": "surgery", "department": "brain"}',
        httpx.ReadTimeout("slow"),
    ],
)
def test_a_bad_answer_of_the_model_is_ignored(answer):
    assert understand("কেমন যেন লাগে সারাদিন", "", TODAY, language_model(answer)) == Heard()


def test_the_model_never_sets_a_date():
    answer = {"intent": "book", "department": "skin", "day": "2026-12-31", "time": "10:00"}
    heard = understand("কেমন যেন লাগে সারাদিন", "", TODAY, language_model(json.dumps(answer)))
    assert heard.day is None and heard.time is None
