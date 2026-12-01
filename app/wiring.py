"""Assemble the agent from settings. Swap in real backends (Google Calendar, HubSpot, email)
here without changing the agent or the tools' interfaces."""

from __future__ import annotations

from dataclasses import dataclass

from app.agent import Agent
from app.config import Settings
from app.llm import LLMClient, OpenAIClient
from app.prompts import build_system_prompt
from app.rag.chunking import load_directory
from app.rag.embeddings import build_embedder
from app.rag.store import VectorStore
from app.tools.base import ToolRegistry
from app.tools.calendar import InMemoryCalendar, calendar_tools
from app.tools.crm import InMemoryCRM, crm_tools
from app.tools.docs import docs_tools
from app.tools.handoff import InMemoryNotifier, handoff_tools


@dataclass
class Services:
    store: VectorStore
    calendar: InMemoryCalendar
    crm: InMemoryCRM
    notifier: InMemoryNotifier


def build_services(settings: Settings) -> Services:
    store = VectorStore(
        build_embedder(settings.embedder),
        mode=settings.retrieval_mode,
        keyword_weight=settings.hybrid_keyword_weight,
    )
    store.add(load_directory(settings.docs_dir))
    return Services(store, InMemoryCalendar(), InMemoryCRM(), InMemoryNotifier())


def build_registry(services: Services) -> ToolRegistry:
    return ToolRegistry(
        docs_tools(services.store)
        + calendar_tools(services.calendar)
        + crm_tools(services.crm)
        + handoff_tools(services.notifier)
    )


def build_agent(settings: Settings, services: Services, llm: LLMClient | None = None) -> Agent:
    if llm is None:
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not set. Copy .env.example to .env.")
        llm = OpenAIClient(settings.openai_api_key, settings.openai_model, settings.openai_base_url)
    return Agent(
        llm=llm,
        tools=build_registry(services),
        system_prompt=build_system_prompt,  # rebuilt per request so the date stays current
        max_steps=settings.max_agent_steps,
    )
