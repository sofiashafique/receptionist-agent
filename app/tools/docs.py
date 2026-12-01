"""Knowledge-base search tool (the RAG part of the agent)."""

from __future__ import annotations

from app.rag.store import VectorStore
from app.tools.base import Tool


def docs_tools(store: VectorStore, k: int = 4) -> list[Tool]:
    def search_docs(query: str) -> dict:
        results = store.search(query, k=k)
        return {
            "results": [
                {
                    "source": r.chunk.source,
                    "section": r.chunk.heading,
                    "text": r.chunk.text,
                    "score": round(r.score, 3),
                }
                for r in results
            ]
        }

    return [
        Tool(
            name="search_docs",
            description=(
                "Search the clinic's documents: hours, location, dentists, treatments, prices, "
                "insurance, payments, policies, aftercare and FAQs. Use before answering any "
                "factual question about the clinic. Search again with different words if the "
                "first results don't answer the question."
            ),
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
            handler=search_docs,
        )
    ]
