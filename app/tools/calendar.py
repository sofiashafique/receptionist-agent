"""Appointment calendar. InMemoryCalendar is used for dev/tests; a Google Calendar
backend will implement the same two methods."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Protocol

from app.tools.base import Tool, ToolError
from app.tools.crm import validate_contact

# weekday() -> (open, close); Sunday (6) closed
DEFAULT_HOURS: dict[int, tuple[time, time]] = {
    **{d: (time(9, 0), time(17, 0)) for d in range(5)},
    5: (time(10, 0), time(14, 0)),
}


class CalendarService(Protocol):
    def available_slots(self, day: str) -> list[str]: ...
    def book(self, day: str, slot: str, name: str, contact: str, reason: str) -> dict: ...
    def find_by_contact(self, contact: str) -> list[dict]: ...
    def cancel(self, booking_id: str, contact: str) -> dict: ...


def _norm(contact: str) -> str:
    return contact.strip().lower().replace(" ", "").replace("-", "")


@dataclass
class Booking:
    id: str
    day: date
    slot: time
    name: str
    contact: str
    reason: str


@dataclass
class InMemoryCalendar:
    hours: dict[int, tuple[time, time]] = field(default_factory=lambda: dict(DEFAULT_HOURS))
    slot_minutes: int = 30
    now: Callable[[], datetime] = datetime.now
    bookings: list[Booking] = field(default_factory=list)

    # ---- parsing & validation -------------------------------------------------
    @staticmethod
    def _parse_day(day: str) -> date:
        try:
            return date.fromisoformat(day)
        except (TypeError, ValueError):
            raise ToolError(f"Invalid date '{day}'. Use YYYY-MM-DD.") from None

    @staticmethod
    def _parse_slot(slot: str) -> time:
        try:
            return time.fromisoformat(slot)
        except (TypeError, ValueError):
            raise ToolError(f"Invalid time '{slot}'. Use HH:MM (24-hour).") from None

    def _all_slots(self, d: date) -> list[time]:
        if d.weekday() not in self.hours:
            return []
        start, end = self.hours[d.weekday()]
        slots, cur = [], datetime.combine(d, start)
        while cur + timedelta(minutes=self.slot_minutes) <= datetime.combine(d, end):
            slots.append(cur.time())
            cur += timedelta(minutes=self.slot_minutes)
        return slots

    def _new_id(self) -> str:
        """Short, readable, unique ID (e.g. BK-48213): easy for patients to read out and for
        the model to repeat without mistakes."""
        existing = {b.id for b in self.bookings}
        while True:
            candidate = f"BK-{secrets.randbelow(100_000):05d}"
            if candidate not in existing:
                return candidate

    def _taken(self, d: date) -> set[time]:
        return {b.slot for b in self.bookings if b.day == d}

    # ---- public API -----------------------------------------------------------
    def available_slots(self, day: str) -> list[str]:
        d = self._parse_day(day)
        now = self.now()
        if d < now.date():
            raise ToolError(f"{day} is in the past.")
        taken = self._taken(d)
        return [
            s.strftime("%H:%M")
            for s in self._all_slots(d)
            if s not in taken and datetime.combine(d, s) > now
        ]

    def book(self, day: str, slot: str, name: str, contact: str, reason: str) -> dict:
        d, t = self._parse_day(day), self._parse_slot(slot)
        if not name.strip() or not contact.strip():
            raise ToolError("Name and contact are required to book.")
        contact = validate_contact(contact)
        if datetime.combine(d, t) <= self.now():
            raise ToolError("Cannot book a time in the past.")
        if d.weekday() not in self.hours:
            raise ToolError(f"The clinic is closed on {d.strftime('%A')}s.")
        if t not in self._all_slots(d):
            raise ToolError(f"{slot} is not a valid appointment slot on {day}.")
        if t in self._taken(d):
            raise ToolError(f"{slot} on {day} is already booked.")
        booking = Booking(self._new_id(), d, t, name.strip(), contact.strip(), reason.strip())
        self.bookings.append(booking)
        return {
            "booking_id": booking.id,
            "day": d.isoformat(),
            "weekday": d.strftime("%A"),
            "time": t.strftime("%H:%M"),
            # The agent guarantees this exact ID reaches the patient, even if the model mistypes it.
            "must_mention": booking.id,
            "confirmation": f"Your booking ID is **{booking.id}**. Please keep it.",
        }

    def find_by_contact(self, contact: str) -> list[dict]:
        key = _norm(validate_contact(contact))
        now = self.now()
        mine = [
            b
            for b in self.bookings
            if _norm(b.contact) == key and datetime.combine(b.day, b.slot) > now
        ]
        return [
            {
                "booking_id": b.id,
                "day": b.day.isoformat(),
                "weekday": b.day.strftime("%A"),
                "time": b.slot.strftime("%H:%M"),
                "reason": b.reason,
            }
            for b in sorted(mine, key=lambda b: (b.day, b.slot))
        ]

    def cancel(self, booking_id: str, contact: str) -> dict:
        key = _norm(validate_contact(contact))
        for b in self.bookings:
            if b.id == booking_id.strip() and _norm(b.contact) == key:
                self.bookings.remove(b)
                return {
                    "cancelled": b.id,
                    "day": b.day.isoformat(),
                    "time": b.slot.strftime("%H:%M"),
                }
        # Same message whether the ID is wrong or the contact doesn't match: don't leak
        # whether a booking exists to someone who doesn't own it.
        raise ToolError("No booking found with that ID for this contact.")


def calendar_tools(calendar: CalendarService) -> list[Tool]:
    def check_availability(day: str) -> dict:
        slots = calendar.available_slots(day)
        weekday = date.fromisoformat(day).strftime("%A")
        result = {"day": day, "weekday": weekday, "available_slots": slots}
        if not slots:
            result["note"] = f"No free slots on {weekday} {day} (closed or fully booked)."
        return result

    def find_my_bookings(contact: str) -> dict:
        return {"bookings": calendar.find_by_contact(contact)}

    def cancel_appointment(booking_id: str, contact: str) -> dict:
        return calendar.cancel(booking_id, contact)

    def book_appointment(day: str, time: str, name: str, contact: str, reason: str = "") -> dict:
        return calendar.book(day, time, name, contact, reason)

    return [
        Tool(
            name="check_availability",
            description="List free appointment slots for a given date.",
            parameters={
                "type": "object",
                "properties": {"day": {"type": "string", "description": "Date as YYYY-MM-DD"}},
                "required": ["day"],
            },
            handler=check_availability,
        ),
        Tool(
            name="book_appointment",
            description=(
                "Book an appointment. Only call after the patient has confirmed the exact "
                "date, time, their name and a phone number or email."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "day": {"type": "string", "description": "YYYY-MM-DD"},
                    "time": {"type": "string", "description": "HH:MM, 24-hour"},
                    "name": {"type": "string"},
                    "contact": {"type": "string", "description": "Phone number or email"},
                    "reason": {"type": "string", "description": "Service or reason for visit"},
                },
                "required": ["day", "time", "name", "contact"],
            },
            handler=book_appointment,
        ),
        Tool(
            name="find_my_bookings",
            description="List the upcoming bookings made with this phone number or email.",
            parameters={
                "type": "object",
                "properties": {"contact": {"type": "string", "description": "Phone or email"}},
                "required": ["contact"],
            },
            handler=find_my_bookings,
        ),
        Tool(
            name="cancel_appointment",
            description=(
                "Cancel a booking. Requires the booking ID and the same phone number or email "
                "used to book. Confirm with the patient before cancelling."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "booking_id": {"type": "string"},
                    "contact": {"type": "string", "description": "Phone or email used to book"},
                },
                "required": ["booking_id", "contact"],
            },
            handler=cancel_appointment,
        ),
    ]
