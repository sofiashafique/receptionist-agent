"""LLM client interface and the OpenAI implementation.

The agent depends only on the LLMClient protocol, so tests use a scripted fake and
you can swap in Claude, Azure OpenAI (Foundry) or a local model without touching the agent.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass(frozen=True)
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = Usage()


class LLMClient(Protocol):
    def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse: ...


def parse_arguments(raw: str | None) -> dict[str, Any]:
    """Models occasionally emit invalid JSON; return a marker the registry will reject."""
    try:
        value = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {"__invalid_json__": raw}
    return value if isinstance(value, dict) else {"__invalid_json__": raw}


class OpenAIClient:
    def __init__(self, api_key: str, model: str, base_url: str = "", temperature: float = 0.2):
        from openai import OpenAI  # lazy import keeps tests dependency-free

        # base_url lets the same client talk to Groq, Gemini, Azure OpenAI or Ollama.
        # Bounded retries/timeout: on rate limits the SDK backs off and retries (logged by the
        # "openai" logger), but a user never waits more than ~30s per call.
        self._client = OpenAI(
            api_key=api_key, base_url=base_url or None, max_retries=2, timeout=30.0
        )
        self.model = model
        self.temperature = temperature

    def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            tools=tools or None,
            temperature=self.temperature,
        )
        msg = resp.choices[0].message
        calls = [
            ToolCall(tc.id, tc.function.name, parse_arguments(tc.function.arguments))
            for tc in (msg.tool_calls or [])
        ]
        usage = (
            Usage(resp.usage.prompt_tokens, resp.usage.completion_tokens) if resp.usage else Usage()
        )
        return LLMResponse(content=msg.content, tool_calls=calls, usage=usage)
