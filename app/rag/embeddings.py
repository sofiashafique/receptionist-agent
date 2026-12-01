"""Embedders. All return L2-normalised float32 matrices of shape (n, dim)."""

from __future__ import annotations

import hashlib
import os
from typing import Protocol

import numpy as np

from app.rag.text import tokenize


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> np.ndarray: ...
    def embed_query(self, text: str) -> np.ndarray: ...


def _normalise(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (m / norms).astype(np.float32)


class HashingEmbedder:
    """Deterministic bag-of-words embedder. No downloads, so it's ideal for tests and CI.

    Retrieval quality is keyword-level; use SentenceTransformerEmbedder in production.
    """

    def __init__(self, dim: int = 1024):
        self.dim = dim

    def _bucket(self, token: str) -> int:
        return int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim

    def embed(self, texts: list[str]) -> np.ndarray:
        m = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for tok in tokenize(text):
                m[row, self._bucket(tok)] += 1.0
        return _normalise(m)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed([text])[0]


class SentenceTransformerEmbedder:
    """Semantic embeddings via sentence-transformers (lazy import)."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = self.model.encode(texts, convert_to_numpy=True, normalize_embeddings=True)
        return np.asarray(vecs, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed([text])[0]


class FastEmbedEmbedder:
    """Semantic embeddings with fastembed (ONNX runtime, CPU only, no PyTorch). Small enough to
    ship in the Cloud Run image. The model downloads once (~70 MB) and is cached."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5"):
        try:
            from fastembed import TextEmbedding
        except ImportError as e:  # pragma: no cover - depends on environment
            raise RuntimeError("EMBEDDER=fastembed needs: pip install fastembed") from e
        self.model = TextEmbedding(model_name=model_name, cache_dir=os.getenv("FASTEMBED_CACHE"))

    def embed(self, texts: list[str]) -> np.ndarray:
        return _normalise(np.asarray(list(self.model.embed(texts)), dtype=np.float32))

    def embed_query(self, text: str) -> np.ndarray:
        # bge models expect a query instruction; fastembed's query_embed adds it.
        return _normalise(np.asarray(list(self.model.query_embed(text)), dtype=np.float32))[0]


def build_embedder(name: str) -> Embedder:
    if name == "hashing":
        return HashingEmbedder()
    if name == "fastembed":
        return FastEmbedEmbedder()
    if name == "sentence-transformers":
        return SentenceTransformerEmbedder()
    raise ValueError(f"Unknown embedder: {name!r}")
