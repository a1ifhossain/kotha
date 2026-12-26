"""The clinic's timetable and its appointments. Nothing here knows about speech."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

_TABLE = """
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY,
    department TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    phone TEXT NOT NULL,
    booked_at TEXT NOT NULL,
    cancelled_at TEXT
);
-- Two calls can ask for the same time at once. The database, not the code, says who was first.
CREATE UNIQUE INDEX IF NOT EXISTS one_patient_per_slot
    ON appointments (department, starts_at) WHERE cancelled_at IS NULL;
"""


@dataclass(frozen=True)
class Appointment:
    id: int
    department: str
    starts_at: datetime
    phone: str


class Clinic:
    def __init__(self, database: str | Path = ":memory:", settings: dict | None = None):
        if settings is None:
            settings = json.loads(
                (Path(__file__).parent / "clinic.json").read_text(encoding="utf-8")
            )
        self.settings = settings
        self.departments: dict[str, dict] = settings["departments"]
        if str(database) != ":memory:":
            Path(database).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(database, check_same_thread=False, isolation_level=None)
        self._db.executescript(_TABLE)

    # --- timetable ---------------------------------------------------------------------

    def weekdays(self, department: str) -> list[int]:
        return [int(day) for day in self.departments[department]["days"]]

    def slots(self, department: str, day: date) -> list[time]:
        hours = self.departments[department]["days"].get(str(day.weekday()))
        if hours is None:
            return []
        start, end = (datetime.combine(day, time.fromisoformat(h)) for h in hours)
        step = timedelta(minutes=self.settings["slot_minutes"])
        return [(start + step * i).time() for i in range((end - start) // step)]

    def free(self, department: str, day: date, now: datetime) -> list[time]:
        if not now.date() <= day <= now.date() + timedelta(days=self.settings["days_ahead"]):
            return []
        rows = self._db.execute(
            "SELECT starts_at FROM appointments"
            " WHERE department = ? AND date(starts_at) = ? AND cancelled_at IS NULL",
            (department, day.isoformat()),
        )
        taken = {datetime.fromisoformat(row[0]).time() for row in rows}
        return [
            slot
            for slot in self.slots(department, day)
            if slot not in taken and datetime.combine(day, slot) > now
        ]

    def next_free_day(self, department: str, after: date, now: datetime) -> date | None:
        for ahead in range(self.settings["days_ahead"] + 1):
            day = after + timedelta(days=ahead)
            if self.free(department, day, now):
                return day
        return None

    # --- appointments ------------------------------------------------------------------

    def book(self, department: str, starts_at: datetime, phone: str, now: datetime) -> bool:
        """Book a slot, or return False when it is not (or no longer) free."""
        if starts_at.time() not in self.free(department, starts_at.date(), now):
            return False
        try:
            self._db.execute(
                "INSERT INTO appointments (department, starts_at, phone, booked_at)"
                " VALUES (?, ?, ?, ?)",
                (department, starts_at.isoformat(" "), phone, now.isoformat(" ", "seconds")),
            )
        except sqlite3.IntegrityError:
            return False
        return True

    def find(self, phone: str, day: date, now: datetime) -> Appointment | None:
        """The next appointment of this number on this day."""
        row = self._db.execute(
            "SELECT id, department, starts_at, phone FROM appointments"
            " WHERE phone = ? AND date(starts_at) = ? AND starts_at > ? AND cancelled_at IS NULL"
            " ORDER BY starts_at LIMIT 1",
            (phone, day.isoformat(), now.isoformat(" ")),
        ).fetchone()
        return Appointment(row[0], row[1], datetime.fromisoformat(row[2]), row[3]) if row else None

    def cancel(self, appointment: Appointment, now: datetime) -> None:
        self._db.execute(
            "UPDATE appointments SET cancelled_at = ? WHERE id = ? AND cancelled_at IS NULL",
            (now.isoformat(" ", "seconds"), appointment.id),
        )

    def upcoming(self, now: datetime) -> list[Appointment]:
        rows = self._db.execute(
            "SELECT id, department, starts_at, phone FROM appointments"
            " WHERE starts_at > ? AND cancelled_at IS NULL ORDER BY starts_at",
            (now.isoformat(" "),),
        )
        return [Appointment(r[0], r[1], datetime.fromisoformat(r[2]), r[3]) for r in rows]
