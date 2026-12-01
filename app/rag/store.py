"""Retrieval over document chunks: keyword (BM25), semantic (embeddings) or hybrid (both).

Hybrid merges the two rankings with Reciprocal Rank Fusion (RRF): each list contributes
1 / (RRF_K + rank). RRF only uses ranks, so it doesn't matter that BM25 scores and cosine
similarities are on different scales.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.rag.bm25 import BM25Index
from app.rag.chunking import Chunk
from app.rag.embeddings import Embedder

MODES = ("keyword", "semantic", "hybrid")
RRF_K = 60
CANDIDATES = 20  # how deep to look into each ranking before fusing


@dataclass(frozen=True)
class SearchResult:
    chunk: Chunk
    score: float


class VectorStore:
    def __init__(
        self,
        embedder: Embedder,
        mode: str = "hybrid",
        min_similarity: float = 0.25,
        keyword_weight: float = 1.0,
    ):
        """keyword_weight scales BM25's vote in hybrid fusion (semantic's vote is 1.0).
        Tune it with `python scripts/eval_retrieval.py --sweep` rather than by guessing."""
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if not 0.0 <= keyword_weight <= 2.0:
            raise ValueError("keyword_weight must be between 0 and 2")
        self.keyword_weight = keyword_weight
        self.embedder = embedder
        self.mode = mode
        self.min_similarity = min_similarity  # semantic matches below this are ignored
        self.chunks: list[Chunk] = []
        self._matrix: np.ndarray | None = None
        self._bm25: BM25Index | None = None

    def __len__(self) -> int:
        return len(self.chunks)

    @staticmethod
    def _text(c: Chunk) -> str:
        return f"{c.source.rsplit('.', 1)[0].replace('-', ' ')}\n{c.heading}\n{c.text}"

    def add(self, chunks: list[Chunk]) -> None:
        if not chunks:
            return
        self.chunks.extend(chunks)
        texts = [self._text(c) for c in self.chunks]
        self._bm25 = BM25Index(texts)
        if self.mode != "keyword":
            self._matrix = self.embedder.embed(texts)

    # ---- rankings: lists of (chunk index, score), best first, only relevant hits ----
    def _keyword_ranking(self, query: str) -> list[tuple[int, float]]:
        scores = self._bm25.scores(query)
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        return [(i, scores[i]) for i in order[:CANDIDATES] if scores[i] > 0]

    def _semantic_ranking(self, query: str) -> list[tuple[int, float]]:
        sims = self._matrix @ self.embedder.embed_query(query)
        order = np.argsort(-sims)[:CANDIDATES]
        return [(int(i), float(sims[i])) for i in order if sims[i] >= self.min_similarity]

    def search(self, query: str, k: int = 3) -> list[SearchResult]:
        if k < 1:
            raise ValueError("k must be >= 1")
        if not self.chunks or not query.strip():
            return []
        if self.mode == "keyword":
            ranking = self._keyword_ranking(query)
        elif self.mode == "semantic":
            ranking = self._semantic_ranking(query)
        else:
            fused: dict[int, float] = {}
            votes = (
                (self._keyword_ranking(query), self.keyword_weight),
                (self._semantic_ranking(query), 1.0),
            )
            for ranked, weight in votes:
                for rank, (i, _) in enumerate(ranked, start=1):
                    fused[i] = fused.get(i, 0.0) + weight / (RRF_K + rank)
            fused = {i: f for i, f in fused.items() if f > 0}
            ranking = sorted(fused.items(), key=lambda kv: -kv[1])
        return [SearchResult(self.chunks[i], score) for i, score in ranking[:k]]
