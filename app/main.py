"""HTTP API. Run locally with:  uvicorn app.main:app --reload"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.agent import Agent, trim_history
from app.config import Settings
from app.ratelimit import RateLimiter, client_key
from app.sessions import SessionStore
from app.wiring import build_agent, build_services

# Show our logs and the OpenAI SDK's retry messages in the server console.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("receptionist")

MAX_HISTORY_MESSAGES = 30
STATIC = Path(__file__).resolve().parent / "static"


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=64)


class ChatResponse(BaseModel):
    reply: str
    session_id: str
    trace: dict


def create_app(agent: Agent | None = None, limiter: RateLimiter | None = None) -> FastAPI:
    app = FastAPI(title="AI Receptionist", version="0.2.0")
    sessions = SessionStore()
    settings = Settings.from_env()
    if limiter is None:
        limiter = RateLimiter(settings.rate_limit_per_minute)
    # The widget can be embedded on other sites (e.g. a client's own website), so /chat must
    # accept cross-origin requests from the allowed origins. No cookies are used.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    def get_agent() -> Agent:
        nonlocal agent
        if agent is None:
            agent = build_agent(settings, build_services(settings))
        return agent

    @app.get("/", include_in_schema=False)
    def landing() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/console", include_in_schema=False)
    def console() -> FileResponse:
        return FileResponse(STATIC / "console.html")

    @app.get("/widget.js", include_in_schema=False)
    def widget() -> FileResponse:
        return FileResponse(
            STATIC / "widget.js",
            media_type="application/javascript",
            headers={"Cache-Control": "public, max-age=300"},
        )

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/chat", response_model=ChatResponse)
    def chat(req: ChatRequest, request: Request) -> ChatResponse:
        if not req.message.strip():
            raise HTTPException(status_code=422, detail="Message is empty.")

        caller = client_key(
            request.headers.get("x-forwarded-for"), request.client.host if request.client else None
        )
        if not limiter.allow(caller):
            raise HTTPException(
                status_code=429,
                detail="Too many messages. Please wait a moment and try again.",
                headers={"Retry-After": str(limiter.retry_after(caller))},
            )

        session_id = req.session_id or uuid.uuid4().hex
        result = get_agent().run(req.message, sessions.get(session_id))
        sessions.set(session_id, trim_history(result.messages, MAX_HISTORY_MESSAGES))
        logger.info("chat session=%s trace=%s", session_id, result.trace.to_dict())
        return ChatResponse(reply=result.reply, session_id=session_id, trace=result.trace.to_dict())

    return app


app = create_app()
