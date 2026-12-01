"""Reply guardrails. Inputs below are real glitched replies from manual testing (30 Nov 2026)."""

import re

from app.guardrails import clean_reply, ensure_mentions
from app.tools.calendar import InMemoryCalendar
from tests.conftest import NOW, FakeLLM, answer, call


def test_abandoned_paragraph_with_invisible_chars_is_removed():
    glitched = (
        "Your appointment for Tuesday 2026-12-08 at 10:00 AM has been cancelled. If you'd like "
        "to book a new time or need anything else, just let me me"
        "\u200b\u200b\u200b\u200b \u200b  …\u200b  \u200b  ...\u200b"
        "\n\nYour appointment for Tuesday 2026-12-08 at 10:00 AM has been cancelled."
        "\n\nIf you'd like to book a new time or need any other assistance, just let me know!"
    )
    assert clean_reply(glitched) == (
        "Your appointment for Tuesday 2026-12-08 at 10:00 AM has been cancelled."
        "\n\nIf you'd like to book a new time or need any other assistance, just let me know!"
    )


def test_stuttered_words_are_collapsed():
    assert clean_reply("just let me me know") == "just let me know"


def test_exact_duplicate_paragraphs_removed():
    assert clean_reply("Hello!\n\nHello!\n\nBye.") == "Hello!\n\nBye."


def test_normal_reply_is_unchanged():
    text = "We're open **Saturday** 10-2 [hours-and-location.md].\n\n- 10:00\n- 10:30"
    assert clean_reply(text) == text


def test_short_similar_paragraphs_are_kept():
    # Only drop "restarted" paragraphs when the shared opening is long enough to be meaningful.
    assert clean_reply("Yes.\n\nYes, we do.") == "Yes.\n\nYes, we do."


def test_missing_value_is_appended_once():
    reply = "Your booking is confirmed! Booking ID: d5…? (Oops! I'll correct that)"
    fixed = ensure_mentions(reply, [("BK-48213", "Your booking ID is **BK-48213**.")])
    assert fixed.endswith("Your booking ID is **BK-48213**.")
    assert ensure_mentions(fixed, [("BK-48213", "x")]) == fixed  # already present: unchanged


def test_present_value_leaves_reply_alone():
    reply = "Booked! Your ID is BK-00042."
    assert ensure_mentions(reply, [("BK-00042", "Your booking ID is BK-00042.")]) == reply


# ---- end to end through the agent ------------------------------------------------


def test_agent_guarantees_exact_booking_id(registry, services):
    llm = FakeLLM(
        [
            call(
                "book_appointment",
                day="2026-12-07",
                time="10:00",
                name="Sara",
                contact="sara@example.com",
            ),
            answer(
                "Your check-up is confirmed! Booking ID: `0f546bd5?` \u2013 actually `0f546bd7`"
            ),
        ]
    )
    from app.agent import Agent

    result = Agent(llm=llm, tools=registry, system_prompt="S").run("book it")
    real_id = services.calendar.bookings[0].id
    assert real_id in result.reply
    assert result.messages[-1]["content"] == result.reply  # history stores the corrected reply


def test_failed_booking_adds_no_id(registry):
    from app.agent import Agent

    llm = FakeLLM(
        [
            call(
                "book_appointment",
                day="2026-12-06",
                time="10:00",
                name="Sara",
                contact="sara@example.com",
            ),
            answer("Sorry, we're closed on Sundays."),
        ]
    )
    result = Agent(llm=llm, tools=registry, system_prompt="S").run("book sunday")
    assert result.reply == "Sorry, we're closed on Sundays."


def test_booking_ids_are_readable_and_unique():
    cal = InMemoryCalendar(now=lambda: NOW)
    ids = [
        cal.book("2026-12-03", slot, name="A", contact="a@example.com", reason="")["booking_id"]
        for slot in cal.available_slots("2026-12-03")
    ]
    assert all(re.fullmatch(r"BK-\d{5}", i) for i in ids)
    assert len(set(ids)) == len(ids)
