"""Registry behaviour and each tool as the agent sees it (through registry.call)."""

import pytest

from app.tools.base import Tool, ToolError, ToolRegistry
from app.tools.crm import InMemoryCRM, validate_contact


def _tool(name="echo", handler=lambda text: {"text": text}):
    return Tool(
        name=name,
        description="Echo text",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
        handler=handler,
    )


# ---- registry -----------------------------------------------------------------


def test_schema_is_openai_function_format():
    schema = _tool().schema()
    assert schema["type"] == "function"
    assert schema["function"]["name"] == "echo"
    assert schema["function"]["parameters"]["required"] == ["text"]


def test_duplicate_tool_names_rejected():
    with pytest.raises(ValueError):
        ToolRegistry([_tool(), _tool()])


def test_successful_call_is_wrapped_with_ok():
    assert ToolRegistry([_tool()]).call("echo", {"text": "hi"}) == {"ok": True, "text": "hi"}


@pytest.mark.parametrize(
    "name, args, error",
    [
        ("missing_tool", {"text": "hi"}, "Unknown tool"),
        ("echo", {}, "Missing required"),
        ("echo", {"text": ""}, "Missing required"),
        ("echo", {"text": "hi", "extra": 1}, "Unknown argument"),
        ("echo", {"__invalid_json__": "{bad"}, "Missing required"),
        ("echo", "not a dict", "JSON object"),
    ],
)
def test_bad_calls_return_errors_instead_of_raising(name, args, error):
    result = ToolRegistry([_tool()]).call(name, args)
    assert result["ok"] is False and error in result["error"]


def test_tool_error_message_is_passed_through():
    def fail(text):
        raise ToolError("Slot already booked")

    assert ToolRegistry([_tool(handler=fail)]).call("echo", {"text": "x"})["error"] == (
        "Slot already booked"
    )


def test_unexpected_exception_is_hidden():
    def crash(text):
        raise KeyError("db_password")

    result = ToolRegistry([_tool(handler=crash)]).call("echo", {"text": "x"})
    assert result == {"ok": False, "error": "Internal error in echo: KeyError"}
    assert "db_password" not in result["error"]


def test_default_registry_exposes_all_tools(registry):
    assert set(registry.names) == {
        "search_docs",
        "check_availability",
        "book_appointment",
        "find_my_bookings",
        "cancel_appointment",
        "create_lead",
        "handoff_to_human",
    }


# ---- contact validation & CRM ---------------------------------------------------


@pytest.mark.parametrize(
    "contact", ["sara@example.com", "+92 300 1234567", "(555) 010-2020", "03001234567"]
)
def test_valid_contacts(contact):
    assert validate_contact(contact) == contact


@pytest.mark.parametrize("contact", ["", "sara@", "12345", "call me maybe", "a@b"])
def test_invalid_contacts(contact):
    with pytest.raises(ToolError):
        validate_contact(contact)


def test_lead_is_created_then_updated_not_duplicated():
    crm = InMemoryCRM()
    first = crm.upsert_lead("Sara", "Sara@Example.com", "Whitening", "Asked about price")
    second = crm.upsert_lead("Sara", "sara@example.com", "Whitening", "Wants Saturday")
    assert first["status"] == "created" and second["status"] == "updated"
    assert first["lead_id"] == second["lead_id"] and len(crm.leads) == 1
    assert next(iter(crm.leads.values())).notes == ["Asked about price", "Wants Saturday"]


def test_create_lead_tool_rejects_bad_contact(registry, services):
    result = registry.call("create_lead", {"name": "A", "contact": "nope", "interest": "Check-up"})
    assert result["ok"] is False and services.crm.leads == {}


# ---- other tools through the registry ---------------------------------------------


def test_search_docs_returns_sources(registry):
    result = registry.call("search_docs", {"query": "cancellation fee"})
    top = result["results"][0]
    assert result["ok"] and top["source"] == "appointments-and-cancellations.md"
    assert "$30" in top["text"]


def test_booking_flow_through_registry(registry, services):
    slots = registry.call("check_availability", {"day": "2026-12-03"})["available_slots"]
    booked = registry.call(
        "book_appointment",
        {"day": "2026-12-03", "time": slots[0], "name": "Sara", "contact": "sara@example.com"},
    )
    assert booked["ok"] and len(services.calendar.bookings) == 1


def test_handoff_sends_notification(registry, services):
    result = registry.call(
        "handoff_to_human",
        {"name": "Sara", "contact": "sara@example.com", "question": "Do you treat braces?"},
    )
    assert result["ok"] and result["status"] == "sent"
    subject, body = services.notifier.sent[0]
    assert "Sara" in subject and "braces" in body


def test_check_availability_reports_weekday_and_closed_days(registry):
    sunday = registry.call("check_availability", {"day": "2026-12-06"})
    assert sunday["weekday"] == "Sunday" and sunday["available_slots"] == []
    assert "No free slots" in sunday["note"]
    thursday = registry.call("check_availability", {"day": "2026-12-03"})
    assert thursday["weekday"] == "Thursday" and "note" not in thursday


def test_reschedule_flow_through_registry(registry, services):
    contact = "sara@example.com"
    old = registry.call(
        "book_appointment",
        {"day": "2026-12-07", "time": "10:00", "name": "Sara", "contact": contact},
    )
    found = registry.call("find_my_bookings", {"contact": contact})["bookings"]
    assert found[0]["booking_id"] == old["booking_id"]
    new = registry.call(
        "book_appointment",
        {"day": "2026-12-08", "time": "10:00", "name": "Sara", "contact": contact},
    )
    cancelled = registry.call(
        "cancel_appointment", {"booking_id": old["booking_id"], "contact": contact}
    )
    assert new["ok"] and cancelled["ok"]
    assert [b.day.isoformat() for b in services.calendar.bookings] == ["2026-12-08"]
