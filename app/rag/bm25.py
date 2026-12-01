"""BM25 keyword ranking (Okapi BM25), implemented directly so it's easy to read and test.

Keyword search is strong on exact terms: prices, names, policy words ("cancellation").
Semantic search is strong on meaning ("does it hurt" ~ "discomfort"). Hybrid uses both.
"""

from __future__ import annotations

import math
from collections import Counter

from app.rag.text import tokenize


class BM25Index:
    def __init__(self, documents: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.doc_tokens = [Counter(tokenize(d)) for d in documents]
        self.doc_len = [sum(c.values()) for c in self.doc_tokens]
        self.avg_len = (sum(self.doc_len) / len(self.doc_len)) if self.doc_len else 0.0
        n = len(documents)
        df: Counter[str] = Counter()
        for counts in self.doc_tokens:
            df.update(counts.keys())
        # BM25+ style idf that stays positive even for very common terms
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: str) -> list[float]:
        terms = tokenize(query)
        out = []
        for counts, length in zip(self.doc_tokens, self.doc_len, strict=False):
            score = 0.0
            for t in terms:
                tf = counts.get(t, 0)
                if tf:
                    norm = self.k1 * (1 - self.b + self.b * length / (self.avg_len or 1))
                    score += self.idf[t] * tf * (self.k1 + 1) / (tf + norm)
            out.append(score)
        return out
