import pytest

from app.tools.base import ToolError
from app.tools.calendar import InMemoryCalendar
from tests.conftest import NOW

BOOK = {"name": "Sara Ali", "contact": "sara@example.com", "reason": "Check-up"}


def test_weekday_has_sixteen_half_hour_slots(calendar):
    slots = calendar.available_slots("2026-12-03")  # Thursday 9-17
    assert slots[0] == "09:00" and slots[-1] == "16:30" and len(slots) == 16


def test_saturday_has_short_hours(calendar):
    assert calendar.available_slots("2026-12-05") == [
        "10:00",
        "10:30",
        "11:00",
        "11:30",
        "12:00",
        "12:30",
        "13:00",
        "13:30",
    ]


def test_sunday_is_closed(calendar):
    assert calendar.available_slots("2026-12-06") == []


def test_today_only_offers_future_slots(calendar):
    slots = calendar.available_slots("2026-12-02")  # now is 10:00
    assert "10:00" not in slots and slots[0] == "10:30"


def test_past_date_is_rejected(calendar):
    with pytest.raises(ToolError, match="past"):
        calendar.available_slots("2026-12-01")


@pytest.mark.parametrize("bad", ["02-12-2026", "tomorrow", "", "2026-13-01"])
def test_invalid_date_format(calendar, bad):
    with pytest.raises(ToolError, match="Invalid date"):
        calendar.available_slots(bad)


def test_booking_removes_slot(calendar):
    result = calendar.book("2026-12-03", "11:00", **BOOK)
    assert result["time"] == "11:00" and len(result["booking_id"]) == 8
    assert "11:00" not in calendar.available_slots("2026-12-03")


def test_double_booking_is_rejected(calendar):
    calendar.book("2026-12-03", "11:00", **BOOK)
    with pytest.raises(ToolError, match="already booked"):
        calendar.book("2026-12-03", "11:00", name="Other", contact="0300 1234567", reason="")


@pytest.mark.parametrize(
    "day, slot, message",
    [
        ("2026-12-06", "11:00", "closed"),  # Sunday
        ("2026-12-03", "08:30", "not a valid"),  # before opening
        ("2026-12-03", "17:00", "not a valid"),  # closing time is not a start slot
        ("2026-12-03", "11:15", "not a valid"),  # misaligned
        ("2026-12-05", "14:00", "not a valid"),  # Saturday closes at 14:00
        ("2026-12-02", "09:30", "past"),  # earlier today
        ("2026-12-03", "25:00", "Invalid time"),
    ],
)
def test_invalid_bookings(calendar, day, slot, message):
    with pytest.raises(ToolError, match=message):
        calendar.book(day, slot, **BOOK)


def test_booking_requires_name_and_contact(calendar):
    with pytest.raises(ToolError, match="required"):
        calendar.book("2026-12-03", "11:00", name=" ", contact="x@y.com", reason="")


def test_custom_slot_length():
    cal = InMemoryCalendar(slot_minutes=60, now=lambda: NOW)
    assert len(cal.available_slots("2026-12-03")) == 8


# ---- contact validation, lookup and cancellation ----------------------------------


def test_booking_rejects_invalid_contact(calendar):
    # Regression: the agent accepted "123" as a phone number.
    with pytest.raises(ToolError, match="not a valid"):
        calendar.book("2026-12-03", "11:00", name="Ali", contact="123", reason="")
    assert calendar.bookings == []


def test_booking_returns_weekday(calendar):
    assert calendar.book("2026-12-05", "10:00", **BOOK)["weekday"] == "Saturday"


def test_find_by_contact_returns_only_own_future_bookings(calendar):
    calendar.book("2026-12-07", "10:00", **BOOK)
    calendar.book("2026-12-03", "09:00", **BOOK)
    calendar.book("2026-12-03", "10:00", name="Omar", contact="0300 1234567", reason="")
    mine = calendar.find_by_contact("SARA@example.com ")
    assert [(b["day"], b["time"]) for b in mine] == [
        ("2026-12-03", "09:00"),
        ("2026-12-07", "10:00"),
    ]
    assert mine[0]["weekday"] == "Thursday"


def test_find_by_contact_excludes_past_bookings():
    clock = {"now": NOW}
    cal = InMemoryCalendar(now=lambda: clock["now"])
    cal.book("2026-12-02", "11:00", **BOOK)
    clock["now"] = NOW.replace(hour=12)
    assert cal.find_by_contact("sara@example.com") == []


def test_cancel_frees_the_slot(calendar):
    booking = calendar.book("2026-12-03", "11:00", **BOOK)
    result = calendar.cancel(booking["booking_id"], "sara@example.com")
    assert result["cancelled"] == booking["booking_id"]
    assert "11:00" in calendar.available_slots("2026-12-03")


def test_cancel_with_matching_phone_formatting(calendar):
    b = calendar.book("2026-12-03", "11:00", name="Omar", contact="0300-1234567", reason="")
    assert calendar.cancel(b["booking_id"], "0300 1234567")["cancelled"] == b["booking_id"]


@pytest.mark.parametrize(
    "booking_id, contact", [("wrongid", "sara@example.com"), (None, "omar@example.com")]
)
def test_cancel_requires_id_and_matching_contact(calendar, booking_id, contact):
    real = calendar.book("2026-12-03", "11:00", **BOOK)["booking_id"]
    with pytest.raises(ToolError, match="No booking found"):
        calendar.cancel(booking_id or real, contact)
    assert len(calendar.bookings) == 1  # someone else's contact can't cancel it
