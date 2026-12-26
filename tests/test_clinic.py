from datetime import date, datetime

from kotha.clinic import Clinic

NOW = datetime(2026, 12, 26, 9, 0)
SLOT = datetime(2026, 12, 27, 10, 30)


def test_one_patient_per_slot():
    clinic = Clinic()
    assert clinic.book("medicine", SLOT, "01712345678", NOW)
    assert not clinic.book("medicine", SLOT, "01812345678", NOW)
    assert clinic.book("child", SLOT, "01812345678", NOW)


def test_the_database_refuses_a_second_booking(tmp_path):
    """Two processes both saw the slot free; only the index can stop the second."""
    one, two = Clinic(tmp_path / "a.db"), Clinic(tmp_path / "a.db")
    two.free = lambda *_: [SLOT.time()]
    assert one.book("medicine", SLOT, "01712345678", NOW)
    assert not two.book("medicine", SLOT, "01812345678", NOW)


def test_a_cancelled_slot_is_free_again():
    clinic = Clinic()
    clinic.book("medicine", SLOT, "01712345678", NOW)
    clinic.cancel(clinic.find("01712345678", SLOT.date(), NOW), NOW)
    assert clinic.find("01712345678", SLOT.date(), NOW) is None
    assert clinic.book("medicine", SLOT, "01812345678", NOW)


def test_free_times():
    clinic = Clinic()
    late = datetime(2026, 12, 26, 11, 45)
    assert [t.hour for t in clinic.free("medicine", late.date(), late)] == [12, 12]
    assert clinic.free("medicine", date(2026, 12, 25), NOW) == []  # yesterday
    assert clinic.free("medicine", date(2027, 3, 1), NOW) == []  # too far ahead
    assert clinic.free("medicine", date(2027, 1, 1), NOW) == []  # a Friday
    assert not clinic.book("medicine", datetime(2026, 12, 27, 10, 10), "01712345678", NOW)
