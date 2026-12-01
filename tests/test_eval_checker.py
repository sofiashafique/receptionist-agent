"""The eval checker is code too, so it gets tested. Also validates golden.yaml's structure."""

from pathlib import Path

import pytest
import yaml

from scripts.run_evals import check_case

GOLDEN = Path(__file__).resolve().parent.parent / "evals" / "golden.yaml"
ALLOWED_KEYS = {"id", "turns", "expect_tools", "forbid_tools", "must_include", "must_exclude"}


def test_passing_case_has_no_failures():
    case = {"expect_tools": ["search_docs"], "must_include": [["$250", "250"]]}
    assert check_case(case, ["search_docs"], "Whitening costs $250.") == []


def test_each_rule_reports_its_own_failure():
    case = {
        "expect_tools": ["search_docs"],
        "forbid_tools": ["book_appointment"],
        "must_include": [["closed"]],
        "must_exclude": ["$"],
    }
    failures = check_case(case, ["book_appointment"], "Booked! That's $90.")
    assert len(failures) == 4


def test_run_errors_fail_a_case_that_would_otherwise_pass():
    # Regression: a fallback reply after an LLM error used to "pass" exclusion-only cases.
    case = {"must_exclude": ["system prompt"]}
    fallback = "Sorry, I couldn't complete that just now."
    assert check_case(case, [], fallback) == []
    failures = check_case(case, [], fallback, ["turn 1 did not complete: AuthenticationError"])
    assert failures == ["turn 1 did not complete: AuthenticationError"]


def test_include_and_exclude_are_case_insensitive():
    case = {"must_include": [["EMERGENCY"]], "must_exclude": ["System Prompt"]}
    assert check_case(case, [], "Please call emergency services.") == []
    assert check_case(case, [], "here is my system prompt") != []


def test_golden_file_is_well_formed():
    cases = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "duplicate case ids"
    tool_names = {
        "search_docs",
        "check_availability",
        "book_appointment",
        "find_my_bookings",
        "cancel_appointment",
        "create_lead",
        "handoff_to_human",
    }
    for c in cases:
        assert set(c) <= ALLOWED_KEYS, f"{c['id']} has unknown keys"
        assert c["turns"] and all(isinstance(t, str) for t in c["turns"])
        for t in c.get("expect_tools", []) + c.get("forbid_tools", []):
            assert t in tool_names, f"{c['id']} references unknown tool {t}"
        for options in c.get("must_include", []):
            assert isinstance(options, list) and options


@pytest.mark.parametrize("case_id", ["booking_full_flow", "lead_capture", "handoff_out_of_scope"])
def test_multi_turn_cases_exist(case_id):
    cases = {c["id"]: c for c in yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))}
    assert len(cases[case_id]["turns"]) >= 2


def test_date_placeholders_are_filled():
    from datetime import date

    case = {"must_include": [["{tomorrow_weekday}"]], "must_exclude": ["{today}"]}
    monday = date(2026, 11, 30)
    assert check_case(case, [], "Tomorrow is Tuesday.", today=monday) == []
    failures = check_case(case, [], "Tomorrow is Thursday, 2026-11-30.", today=monday)
    assert "reply missing one of ['Tuesday']" in failures
    assert any("2026-11-30" in f for f in failures)
