"""The agent loop: call the LLM, run any tools it asks for, feed results back, repeat."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.guardrails import clean_reply, ensure_mentions
from app.llm import LLMClient
from app.tools.base import ToolRegistry

logger = logging.getLogger("receptionist.agent")

BUSY_REPLY = (
    "We're getting a lot of messages right now. Please try again in a minute, or call us on "
    "(555) 010-2020."
)

FALLBACK_REPLY = (
    "Sorry, I couldn't complete that just now. Could you rephrase, or would you like me to "
    "pass your question to our staff?"
)


def trim_history(messages: list[dict], max_messages: int) -> list[dict]:
    """Keep the most recent messages, but always start at a user turn so we never send an
    orphaned tool result (the API rejects 'tool' messages without their tool_calls)."""
    recent = messages[-max_messages:] if max_messages > 0 else []
    for i, m in enumerate(recent):
        if m.get("role") == "user":
            return recent[i:]
    return []


@dataclass
class ToolTrace:
    name: str
    arguments: dict[str, Any]
    ok: bool
    latency_ms: float
    error: str | None = None


@dataclass
class RunTrace:
    """Per-request observability: what ran, how long, how many tokens."""

    steps: int = 0
    tool_calls: list[ToolTrace] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    stopped_reason: str = ""  # "answered" | "max_steps" | "llm_error"
    error: str | None = None  # set when the LLM call fails, so failures are never silent

    def to_dict(self) -> dict[str, Any]:
        return {
            "steps": self.steps,
            "tool_calls": [t.__dict__ for t in self.tool_calls],
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "latency_ms": round(self.latency_ms, 1),
            "stopped_reason": self.stopped_reason,
            "error": self.error,
        }


@dataclass
class AgentResult:
    reply: str
    trace: RunTrace
    messages: list[dict]  # full updated conversation, for session memory


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        tools: ToolRegistry,
        system_prompt: str | Callable[[], str],
        max_steps: int = 6,
    ):
        """system_prompt may be a callable so it is rebuilt per request (e.g. today's date
        stays correct on a server that runs for days)."""
        if max_steps < 1:
            raise ValueError("max_steps must be >= 1")
        self.llm = llm
        self.tools = tools
        self.system_prompt = system_prompt
        self.max_steps = max_steps

    def run(self, user_message: str, history: list[dict] | None = None) -> AgentResult:
        trace = RunTrace()
        started = time.perf_counter()
        prompt = self.system_prompt() if callable(self.system_prompt) else self.system_prompt
        messages = [{"role": "system", "content": prompt}]
        messages += [m for m in (history or []) if m.get("role") != "system"]
        messages.append({"role": "user", "content": user_message})

        reply = FALLBACK_REPLY
        trace.stopped_reason = "max_steps"
        must_mention: list[tuple[str, str]] = []  # (value, sentence) the reply must contain
        for _ in range(self.max_steps):
            trace.steps += 1
            try:
                response = self.llm.complete(messages, self.tools.schemas())
            except Exception as e:
                # The user still gets a polite fallback, but we log and record the real cause.
                logger.exception("LLM call failed")
                trace.stopped_reason = "llm_error"
                trace.error = f"{type(e).__name__}: {e}"[:500]
                if "RateLimit" in type(e).__name__:
                    reply = BUSY_REPLY
                break
            trace.prompt_tokens += response.usage.prompt_tokens
            trace.completion_tokens += response.usage.completion_tokens

            if not response.tool_calls:
                reply = clean_reply((response.content or "").strip()) or FALLBACK_REPLY
                reply = ensure_mentions(reply, must_mention)
                messages.append({"role": "assistant", "content": reply})
                trace.stopped_reason = "answered"
                break

            messages.append(
                {
                    "role": "assistant",
                    "content": response.content,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                        }
                        for tc in response.tool_calls
                    ],
                }
            )
            for tc in response.tool_calls:
                t0 = time.perf_counter()
                result = self.tools.call(tc.name, tc.arguments)
                if result["ok"] and result.get("must_mention"):
                    must_mention.append((result["must_mention"], result.get("confirmation", "")))
                trace.tool_calls.append(
                    ToolTrace(
                        name=tc.name,
                        arguments=tc.arguments,
                        ok=result["ok"],
                        latency_ms=(time.perf_counter() - t0) * 1000,
                        error=result.get("error"),
                    )
                )
                messages.append(
                    {"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)}
                )

        trace.latency_ms = (time.perf_counter() - started) * 1000
        return AgentResult(reply=reply, trace=trace, messages=messages[1:])
