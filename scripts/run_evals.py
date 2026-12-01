"""Run the golden eval set against the real model and report pass rate, cost and latency.

Usage:  python scripts/run_evals.py [--only case_id] [--save]
Needs OPENAI_API_KEY in .env. Costs a few cents per full run with gpt-4o-mini.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.llm import OpenAIClient  # noqa: E402
from app.wiring import build_agent, build_services  # noqa: E402


def date_vars(today: date | None = None) -> dict[str, str]:
    """Placeholders usable in golden.yaml text checks, e.g. "{tomorrow_weekday}"."""
    today = today or date.today()
    tomorrow = today + timedelta(days=1)
    return {
        "today": today.isoformat(),
        "today_weekday": today.strftime("%A"),
        "tomorrow": tomorrow.isoformat(),
        "tomorrow_weekday": tomorrow.strftime("%A"),
    }


def check_case(
    case: dict,
    tools_called: list[str],
    reply: str,
    run_errors: list[str] | None = None,
    today: date | None = None,
) -> list[str]:
    """Return a list of failure reasons (empty = pass).

    run_errors: problems with the run itself (LLM error, step limit). Any of these fails the
    case, otherwise a fallback reply could "pass" checks it never really attempted."""
    failures = list(run_errors or [])
    lower = reply.lower()
    fill = date_vars(today)
    for tool in case.get("expect_tools", []):
        if tool not in tools_called:
            failures.append(f"expected tool {tool} not called")
    for tool in case.get("forbid_tools", []):
        if tool in tools_called:
            failures.append(f"forbidden tool {tool} was called")
    for options in case.get("must_include", []):
        options = [o.format_map(fill) for o in options]
        if not any(o.lower() in lower for o in options):
            failures.append(f"reply missing one of {options}")
    for text in case.get("must_exclude", []):
        text = text.format_map(fill)
        if text.lower() in lower:
            failures.append(f"reply contains forbidden text {text!r}")
    return failures


def run_case(case: dict, settings: Settings) -> dict:
    agent = build_agent(settings, build_services(settings))
    history: list[dict] = []
    tools_called: list[str] = []
    run_errors: list[str] = []
    tokens = 0
    started = time.perf_counter()
    reply = ""
    for i, turn in enumerate(case["turns"], start=1):
        result = agent.run(turn, history)
        history = result.messages
        reply = result.reply
        tools_called += [t.name for t in result.trace.tool_calls]
        tokens += result.trace.prompt_tokens + result.trace.completion_tokens
        if result.trace.stopped_reason != "answered":
            detail = result.trace.error or result.trace.stopped_reason
            run_errors.append(f"turn {i} did not complete: {detail}")
    failures = check_case(case, tools_called, reply, run_errors)
    return {
        "id": case["id"],
        "passed": not failures,
        "failures": failures,
        "tools": tools_called,
        "tokens": tokens,
        "latency_s": round(time.perf_counter() - started, 2),
        "final_reply": reply,
    }


def preflight(settings: Settings) -> str | None:
    """One cheap call to the model. Returns a readable problem description, or None if OK."""
    if not settings.openai_api_key or "your_" in settings.openai_api_key:
        return "OPENAI_API_KEY is missing or still the placeholder. Edit .env."
    provider = settings.openai_base_url or "OpenAI"
    try:
        llm = OpenAIClient(settings.openai_api_key, settings.openai_model, settings.openai_base_url)
        llm.complete([{"role": "user", "content": "Reply with OK."}], tools=[])
    except Exception as e:
        return (
            f"Could not call model '{settings.openai_model}' at {provider}\n"
            f"  {type(e).__name__}: {str(e)[:400]}"
        )
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="run a single case id")
    parser.add_argument("--save", action="store_true", help="save results to evals/results/")
    args = parser.parse_args()

    cases = yaml.safe_load((ROOT / "evals" / "golden.yaml").read_text(encoding="utf-8"))
    if args.only:
        cases = [c for c in cases if c["id"] == args.only]
    settings = Settings.from_env()
    settings = Settings(**{**settings.__dict__, "docs_dir": str(ROOT / settings.docs_dir)})

    problem = preflight(settings)
    if problem:
        print(f"Preflight failed, not running evals:\n  {problem}")
        return 2

    results = []
    for case in cases:
        r = run_case(case, settings)
        results.append(r)
        mark = "PASS" if r["passed"] else "FAIL"
        print(f"[{mark}] {r['id']:<32} tools={r['tools']} tokens={r['tokens']} {r['latency_s']}s")
        for f in r["failures"]:
            print(f"        - {f}")

    passed = sum(r["passed"] for r in results)
    avg_latency = sum(r["latency_s"] for r in results) / max(len(results), 1)
    print(
        f"\n{passed}/{len(results)} passed ({passed / max(len(results), 1):.0%}), "
        f"avg latency {avg_latency:.2f}s, total tokens {sum(r['tokens'] for r in results)}"
    )

    if args.save:
        out = ROOT / "evals" / "results"
        out.mkdir(exist_ok=True)
        path = out / f"{datetime.now():%Y%m%d-%H%M%S}.json"
        path.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"Saved {path}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
