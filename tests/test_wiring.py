import pytest

from app.agent import Agent
from app.config import Settings
from app.wiring import build_agent, build_services
from tests.conftest import DOCS_DIR, FakeLLM, answer


def test_settings_read_from_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-test")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("MAX_AGENT_STEPS", "3")
    monkeypatch.setenv("EMBEDDER", "hashing")
    s = Settings.from_env()
    assert (s.openai_model, s.max_agent_steps, s.embedder) == ("gpt-test", 3, "hashing")
    assert s.openai_base_url == "https://api.groq.com/openai/v1"


def test_allowed_origins_parsed(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example, https://b.example ,")
    assert Settings.from_env().allowed_origins == ("https://a.example", "https://b.example")
    monkeypatch.delenv("ALLOWED_ORIGINS")
    assert Settings.from_env().allowed_origins == ("*",)


def test_services_index_all_documents():
    services = build_services(Settings(docs_dir=str(DOCS_DIR)))
    assert len(services.store) > 50
    sources = {c.source for c in services.store.chunks}
    assert sources == {p.name for p in DOCS_DIR.iterdir()}  # every .md and the PDF
    assert "price-list.pdf" in sources


def test_build_agent_with_injected_llm_runs_end_to_end():
    settings = Settings(docs_dir=str(DOCS_DIR), max_agent_steps=4)
    agent = build_agent(settings, build_services(settings), llm=FakeLLM([answer("Hi!")]))
    assert isinstance(agent, Agent) and agent.max_steps == 4
    assert callable(agent.system_prompt) and "Bright Smile" in agent.system_prompt()
    assert agent.run("hello").reply == "Hi!"


def test_build_agent_without_api_key_fails_clearly():
    settings = Settings(docs_dir=str(DOCS_DIR), openai_api_key="")
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        build_agent(settings, build_services(settings))
