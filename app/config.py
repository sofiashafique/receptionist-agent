"""Settings loaded from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    # Any OpenAI-compatible provider: Groq, Gemini, Azure, local Ollama. Empty = OpenAI.
    openai_base_url: str = ""
    embedder: str = "hashing"  # hashing (offline/tests) | fastembed | sentence-transformers
    retrieval_mode: str = "hybrid"  # keyword | semantic | hybrid
    hybrid_keyword_weight: float = 1.0  # BM25's vote in hybrid fusion; tune with --sweep
    docs_dir: str = "data/business"
    max_agent_steps: int = 6
    rate_limit_per_minute: int = 20  # per client, on /chat
    # Websites allowed to embed the widget. "*" = any (fine for a public demo without cookies).
    allowed_origins: tuple[str, ...] = ("*",)

    @classmethod
    def from_env(cls) -> "Settings":
        try:
            from dotenv import load_dotenv  # optional dependency

            load_dotenv()
        except ImportError:
            pass
        return cls(
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            openai_model=os.getenv("OPENAI_MODEL", cls.openai_model),
            openai_base_url=os.getenv("OPENAI_BASE_URL", cls.openai_base_url),
            embedder=os.getenv("EMBEDDER", cls.embedder),
            retrieval_mode=os.getenv("RETRIEVAL_MODE", cls.retrieval_mode),
            hybrid_keyword_weight=float(
                os.getenv("HYBRID_KEYWORD_WEIGHT", cls.hybrid_keyword_weight)
            ),
            docs_dir=os.getenv("DOCS_DIR", cls.docs_dir),
            max_agent_steps=int(os.getenv("MAX_AGENT_STEPS", cls.max_agent_steps)),
            rate_limit_per_minute=int(
                os.getenv("RATE_LIMIT_PER_MINUTE", cls.rate_limit_per_minute)
            ),
            allowed_origins=tuple(
                o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()
            ),
        )
