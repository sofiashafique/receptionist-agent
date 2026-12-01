"""Shared fixtures. Tests never call a real LLM or network: the LLM is a scripted fake and
time is frozen, so every run is fast and deterministic."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from app.llm import LLMResponse, ToolCall, Usage
from app.rag.chunking import load_directory
from app.rag.embeddings import HashingEmbedder
from app.rag.store import VectorStore
from app.tools.calendar import InMemoryCalendar
from app.tools.crm import InMemoryCRM
from app.tools.handoff import InMemoryNotifier
from app.wiring import Services, build_registry

DOCS_DIR = Path(__file__).resolve().parent.parent / "data" / "business"

# Wednesday 2 Dec 2026, 10:00. Tomorrow = Thu 3rd, Sat = 5th, Sun = 6th, Mon = 7th.
NOW = datetime(2026, 12, 2, 10, 0)


class FakeLLM:
    """Returns pre-scripted responses in order and records what it was sent."""

    def __init__(self, responses: list[LLMResponse | Exception]):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def complete(self, messages: list[dict], tools: list[dict]) -> LLMResponse:
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        if not self.responses:
            raise AssertionError("FakeLLM ran out of scripted responses")
        nxt = self.responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def answer(text: str, prompt: int = 10, completion: int = 5) -> LLMResponse:
    return LLMResponse(content=text, usage=Usage(prompt, completion))


def call(tool_name: str, /, call_id: str = "c1", **arguments) -> LLMResponse:
    # tool_name is positional-only so tools can take a "name" argument
    return LLMResponse(
        content=None, tool_calls=[ToolCall(call_id, tool_name, arguments)], usage=Usage(10, 5)
    )


@pytest.fixture
def store() -> VectorStore:
    s = VectorStore(HashingEmbedder())
    s.add(load_directory(DOCS_DIR))
    return s


@pytest.fixture
def calendar() -> InMemoryCalendar:
    return InMemoryCalendar(now=lambda: NOW)


@pytest.fixture
def services(store, calendar) -> Services:
    return Services(store=store, calendar=calendar, crm=InMemoryCRM(), notifier=InMemoryNotifier())


@pytest.fixture
def registry(services):
    return build_registry(services)
