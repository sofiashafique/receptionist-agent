"""HTTP-level tests. Skipped automatically if FastAPI isn't installed."""

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app.agent import Agent  # noqa: E402
from app.main import create_app  # noqa: E402
from app.ratelimit import RateLimiter  # noqa: E402
from tests.conftest import FakeLLM, answer, call  # noqa: E402

pytestmark = pytest.mark.api


@pytest.fixture
def client_and_llm(registry):
    llm = FakeLLM([])
    agent = Agent(llm=llm, tools=registry, system_prompt="SYSTEM")
    return TestClient(create_app(agent, limiter=RateLimiter(100))), llm


def test_rate_limit_returns_429_without_calling_the_model(registry):
    llm = FakeLLM([answer("1"), answer("2")])
    agent = Agent(llm=llm, tools=registry, system_prompt="SYSTEM")
    client = TestClient(create_app(agent, limiter=RateLimiter(2)))
    for _ in range(2):
        assert client.post("/chat", json={"message": "hi"}).status_code == 200
    blocked = client.post("/chat", json={"message": "hi"})
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1
    assert len(llm.calls) == 2  # the blocked request never reached the LLM


def test_session_id_length_is_limited(client_and_llm):
    client, llm = client_and_llm
    assert client.post("/chat", json={"message": "hi", "session_id": "x" * 65}).status_code == 422
    assert llm.calls == []


def test_health(client_and_llm):
    client, _ = client_and_llm
    assert client.get("/health").json() == {"status": "ok"}


def test_landing_page_embeds_widget(client_and_llm):
    client, llm = client_and_llm
    res = client.get("/")
    assert res.status_code == 200 and "text/html" in res.headers["content-type"]
    assert '<script src="/widget.js"' in res.text and "fictional clinic" in res.text
    assert llm.calls == []  # loading pages never calls the model


def test_console_page(client_and_llm):
    client, _ = client_and_llm
    res = client.get("/console")
    assert res.status_code == 200 and 'id="messages"' in res.text and "Behind the scenes" in res.text


def test_widget_script(client_and_llm):
    client, _ = client_and_llm
    res = client.get("/widget.js")
    assert res.status_code == 200
    assert "javascript" in res.headers["content-type"]
    assert "attachShadow" in res.text and "/chat" in res.text


def test_chat_allows_cross_origin_widget(client_and_llm):
    client, llm = client_and_llm
    llm.responses = [answer("hi")]
    preflight = client.options(
        "/chat",
        headers={"Origin": "https://client-site.example", "Access-Control-Request-Method": "POST",
                 "Access-Control-Request-Headers": "content-type"},
    )
    assert preflight.status_code == 200
    res = client.post("/chat", json={"message": "hi"}, headers={"Origin": "https://client-site.example"})
    assert res.headers["access-control-allow-origin"] in ("*", "https://client-site.example")


def test_chat_returns_reply_session_and_trace(client_and_llm):
    client, llm = client_and_llm
    llm.responses = [call("search_docs", query="hours"), answer("We open at 9.")]
    body = client.post("/chat", json={"message": "When do you open?"}).json()
    assert body["reply"] == "We open at 9."
    assert body["session_id"]
    assert body["trace"]["tool_calls"][0]["name"] == "search_docs"


def test_session_memory_carries_over(client_and_llm):
    client, llm = client_and_llm
    llm.responses = [answer("Hi Sara"), answer("Your name is Sara")]
    sid = client.post("/chat", json={"message": "I'm Sara"}).json()["session_id"]
    client.post("/chat", json={"message": "What's my name?", "session_id": sid})
    second_call_roles = [m["role"] for m in llm.calls[1]["messages"]]
    assert second_call_roles == ["system", "user", "assistant", "user"]


def test_sessions_are_isolated(client_and_llm):
    client, llm = client_and_llm
    llm.responses = [answer("a"), answer("b")]
    client.post("/chat", json={"message": "secret", "session_id": "s1"})
    client.post("/chat", json={"message": "hello", "session_id": "s2"})
    assert all(m["content"] != "secret" for m in llm.calls[1]["messages"])


@pytest.mark.parametrize("payload", [{}, {"message": ""}, {"message": "   "}, {"message": "x" * 2001}])
def test_invalid_messages_rejected(client_and_llm, payload):
    client, llm = client_and_llm
    assert client.post("/chat", json=payload).status_code == 422
    assert llm.calls == []
