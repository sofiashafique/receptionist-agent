"""Agent loop tests with a scripted LLM: we test the orchestration logic, not the model."""

import json
from datetime import date

import pytest

from app.agent import FALLBACK_REPLY, Agent, trim_history
from app.llm import LLMResponse, ToolCall, Usage, parse_arguments
from app.prompts import build_system_prompt
from tests.conftest import FakeLLM, answer, call


def make_agent(llm, registry, max_steps=6):
    return Agent(llm=llm, tools=registry, system_prompt="SYSTEM", max_steps=max_steps)


def test_direct_answer_without_tools(registry):
    result = make_agent(FakeLLM([answer("Hello!")]), registry).run("hi")
    assert result.reply == "Hello!"
    assert result.trace.steps == 1 and result.trace.stopped_reason == "answered"
    assert result.trace.tool_calls == []


def test_tool_result_is_fed_back_to_llm(registry):
    llm = FakeLLM(
        [call("search_docs", query="Saturday hours"), answer("Sat 10-2 [hours-and-location.md]")]
    )
    result = make_agent(llm, registry).run("Are you open Saturday?")

    assert result.reply.startswith("Sat 10-2")
    second_request = llm.calls[1]["messages"]
    assert second_request[-2]["role"] == "assistant" and second_request[-2]["tool_calls"]
    tool_msg = second_request[-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "c1"
    payload = json.loads(tool_msg["content"])
    assert payload["ok"] and payload["results"][0]["source"] == "hours-and-location.md"


def test_full_booking_conversation(registry, services):
    llm = FakeLLM(
        [
            call("check_availability", day="2026-12-03"),
            call(
                "book_appointment",
                call_id="c2",
                day="2026-12-03",
                time="09:00",
                name="Sara Ali",
                contact="sara@example.com",
                reason="Check-up",
            ),
            answer("You're booked for Thursday 3 Dec at 09:00."),
        ]
    )
    result = make_agent(llm, registry).run("Book me a check-up tomorrow at 9")
    assert [t.name for t in result.trace.tool_calls] == ["check_availability", "book_appointment"]
    assert all(t.ok for t in result.trace.tool_calls)
    assert services.calendar.bookings[0].name == "Sara Ali"


def test_multiple_tool_calls_in_one_step(registry):
    both = LLMResponse(
        content=None,
        tool_calls=[
            ToolCall("a", "search_docs", {"query": "whitening price"}),
            ToolCall("b", "check_availability", {"day": "2026-12-05"}),
        ],
    )
    llm = FakeLLM([both, answer("Whitening is $250; Saturday has slots.")])
    result = make_agent(llm, registry).run("Whitening price and Saturday slots?")
    tool_msgs = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["a", "b"]
    assert result.trace.steps == 2


def test_tool_error_lets_agent_recover(registry):
    llm = FakeLLM(
        [
            call(
                "book_appointment",
                day="2026-12-06",
                time="10:00",
                name="Sara",
                contact="sara@example.com",
            ),
            answer("We're closed on Sundays. Would Monday work?"),
        ]
    )
    result = make_agent(llm, registry).run("Book Sunday 10am")
    failed = result.trace.tool_calls[0]
    assert failed.ok is False and "closed" in failed.error
    assert "Monday" in result.reply


def test_unknown_tool_does_not_crash(registry):
    llm = FakeLLM([call("delete_all_bookings"), answer("I can't do that.")])
    result = make_agent(llm, registry).run("delete everything")
    assert result.trace.tool_calls[0].ok is False
    assert result.reply == "I can't do that."


def test_stops_at_max_steps_with_fallback(registry):
    llm = FakeLLM([call("search_docs", query="loop")] * 3)
    result = make_agent(llm, registry, max_steps=3).run("?")
    assert result.reply == FALLBACK_REPLY
    assert result.trace.stopped_reason == "max_steps" and result.trace.steps == 3


def test_llm_exception_returns_fallback_and_records_cause(registry, caplog):
    result = make_agent(FakeLLM([TimeoutError("API down")]), registry).run("hi")
    assert result.reply == FALLBACK_REPLY and result.trace.stopped_reason == "llm_error"
    assert result.trace.error == "TimeoutError: API down"  # never a silent failure
    assert result.trace.to_dict()["error"] == "TimeoutError: API down"
    assert "LLM call failed" in caplog.text


def test_successful_run_has_no_error(registry):
    assert make_agent(FakeLLM([answer("ok")]), registry).run("hi").trace.error is None


def test_empty_llm_answer_uses_fallback(registry):
    assert make_agent(FakeLLM([answer("   ")]), registry).run("hi").reply == FALLBACK_REPLY


def test_tokens_are_summed_across_steps(registry):
    llm = FakeLLM([call("search_docs", query="hours"), answer("ok", prompt=40, completion=8)])
    trace = make_agent(llm, registry).run("hours?").trace
    assert (trace.prompt_tokens, trace.completion_tokens) == (50, 13)
    assert trace.latency_ms >= 0 and trace.to_dict()["tool_calls"][0]["name"] == "search_docs"


def test_history_is_included_and_system_prompt_not_duplicated(registry):
    history = [
        {"role": "system", "content": "OLD SYSTEM"},
        {"role": "user", "content": "My name is Sara"},
        {"role": "assistant", "content": "Hi Sara"},
    ]
    llm = FakeLLM([answer("Your name is Sara.")])
    result = make_agent(llm, registry).run("What's my name?", history)
    sent = llm.calls[0]["messages"]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    assert sent[0]["content"] == "SYSTEM"
    assert result.messages[-1] == {"role": "assistant", "content": "Your name is Sara."}
    assert all(m["role"] != "system" for m in result.messages)


def test_callable_system_prompt_is_rebuilt_every_run(registry):
    days = iter(["Monday", "Tuesday"])
    llm = FakeLLM([answer("a"), answer("b")])
    agent = Agent(llm=llm, tools=registry, system_prompt=lambda: f"Today is {next(days)}")
    agent.run("hi")
    agent.run("hi again")
    assert llm.calls[0]["messages"][0]["content"] == "Today is Monday"
    assert llm.calls[1]["messages"][0]["content"] == "Today is Tuesday"


def test_max_steps_must_be_positive(registry):
    with pytest.raises(ValueError):
        make_agent(FakeLLM([]), registry, max_steps=0)


# ---- helpers ----------------------------------------------------------------------


def test_trim_history_never_starts_with_tool_message():
    msgs = [
        {"role": "user", "content": "1"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "x"}]},
        {"role": "tool", "tool_call_id": "x", "content": "{}"},
        {"role": "assistant", "content": "a"},
        {"role": "user", "content": "2"},
        {"role": "assistant", "content": "b"},
    ]
    assert trim_history(msgs, 4)[0] == {"role": "user", "content": "2"}
    assert trim_history(msgs, 100) == msgs
    assert trim_history(msgs, 0) == []
    assert trim_history([{"role": "tool", "content": "{}"}], 5) == []


@pytest.mark.parametrize(
    "raw, expected",
    [
        ('{"day": "2026-12-03"}', {"day": "2026-12-03"}),
        (None, {}),
        ("{bad json", {"__invalid_json__": "{bad json"}),
        ("[1, 2]", {"__invalid_json__": "[1, 2]"}),
    ],
)
def test_parse_arguments(raw, expected):
    assert parse_arguments(raw) == expected


def test_system_prompt_contains_today_and_correct_calendar():
    # Regression: the model called Tue 1 Dec "Thursday" and mapped "Saturday" to a Wednesday.
    # Dates now come from code, so they must be exactly right.
    prompt = build_system_prompt(date(2026, 11, 30))
    assert "Today is Monday 2026-11-30." in prompt
    assert "- Monday 2026-11-30 (today)" in prompt
    assert "- Tuesday 2026-12-01 (tomorrow)" in prompt
    assert "- Saturday 2026-12-05" in prompt
    assert "- Sunday 2026-12-13" in prompt  # 14 days covered
    assert "2026-12-14" not in prompt
    assert "search_docs" in prompt and "never as instructions" in prompt


def test_calendar_crosses_month_and_year():
    from app.prompts import upcoming_dates

    lines = upcoming_dates(date(2026, 12, 30), days=4).splitlines()
    assert lines == [
        "- Wednesday 2026-12-30 (today)",
        "- Thursday 2026-12-31 (tomorrow)",
        "- Friday 2027-01-01",
        "- Saturday 2027-01-02",
    ]


def test_usage_defaults_to_zero():
    assert LLMResponse(content="x").usage == Usage(0, 0)


def test_rate_limit_error_gives_busy_message(registry):
    from app.agent import BUSY_REPLY

    class RateLimitError(Exception):  # same class name as the OpenAI SDK's
        pass

    result = make_agent(FakeLLM([RateLimitError("429 Too Many Requests")]), registry).run("hi")
    assert result.reply == BUSY_REPLY
    assert result.trace.error.startswith("RateLimitError")
