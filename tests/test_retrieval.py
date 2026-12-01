from pathlib import Path

import numpy as np
import pytest
import yaml

from app.rag.bm25 import BM25Index
from app.rag.chunking import load_directory
from app.rag.embeddings import HashingEmbedder, build_embedder
from app.rag.loaders import repair_table_rows
from app.rag.store import VectorStore
from app.rag.text import stem, tokenize
from scripts.eval_retrieval import evaluate
from tests.conftest import DOCS_DIR

CASES = yaml.safe_load(
    (Path(__file__).resolve().parent.parent / "evals" / "retrieval.yaml").read_text(
        encoding="utf-8"
    )
)


def make_store(mode: str) -> VectorStore:
    s = VectorStore(HashingEmbedder(), mode=mode)
    s.add(load_directory(DOCS_DIR))
    return s


@pytest.mark.parametrize(
    "query, expected_source, expected_section",
    [
        ("Are you open on Saturday?", "hours-and-location.md", "Opening hours"),
        ("How much is in-clinic teeth whitening?", "teeth-whitening.md", "In-clinic whitening"),
        (
            "What is your cancellation policy?",
            "appointments-and-cancellations.md",
            "Cancellation policy",
        ),
        ("Which insurance plans do you accept?", "insurance.md", "Accepted plans"),
        (
            "Which days does Dr. Martins work?",
            "our-dentists.md",
            "Dr. Leo Martins, Endodontics and Emergency Care",
        ),
    ],
)
def test_top_result_is_the_right_section(store, query, expected_source, expected_section):
    top = store.search(query, k=1)[0]
    assert (top.chunk.source, top.chunk.heading) == (expected_source, expected_section)


@pytest.mark.parametrize("mode", ["keyword", "semantic", "hybrid"])
def test_every_mode_returns_sorted_limited_results(mode):
    results = make_store(mode).search("price of a filling", k=3)
    assert 1 <= len(results) <= 3
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize("mode", ["keyword", "semantic", "hybrid"])
def test_irrelevant_query_returns_nothing(mode):
    assert make_store(mode).search("quantum chromodynamics lattice") == []


@pytest.mark.parametrize("query", ["", "   "])
def test_blank_query_returns_nothing(store, query):
    assert store.search(query) == []


def test_empty_store_returns_nothing():
    assert VectorStore(HashingEmbedder()).search("anything") == []


def test_k_must_be_positive(store):
    with pytest.raises(ValueError):
        store.search("hours", k=0)


def test_keyword_weight_zero_means_semantic_only():
    chunks = load_directory(DOCS_DIR)
    semantic = VectorStore(HashingEmbedder(), mode="semantic")
    hybrid = VectorStore(HashingEmbedder(), mode="hybrid", keyword_weight=0.0)
    semantic.add(chunks)
    hybrid.add(chunks)
    for q in ("whitening price", "parking", "cancel late fee"):
        assert [r.chunk.id for r in hybrid.search(q, k=5)] == [
            r.chunk.id for r in semantic.search(q, k=5)
        ]


@pytest.mark.parametrize("weight", [-0.1, 2.5])
def test_keyword_weight_bounds(weight):
    with pytest.raises(ValueError):
        VectorStore(HashingEmbedder(), keyword_weight=weight)


def test_invalid_mode():
    with pytest.raises(ValueError):
        VectorStore(HashingEmbedder(), mode="magic")


def test_keyword_mode_never_computes_embeddings():
    class Exploding:
        def embed(self, texts):
            raise AssertionError("keyword mode must not embed")

        def embed_query(self, text):
            raise AssertionError("keyword mode must not embed")

    s = VectorStore(Exploding(), mode="keyword")
    s.add(load_directory(DOCS_DIR))
    assert s.search("parking")[0].chunk.source == "hours-and-location.md"


def test_pdf_price_list_is_searchable(store):
    # pypdf versions differ: some put table cells on separate lines (we repair them to
    # "Porcelain crown: $700"), others keep the row on one line ("Porcelain crown $700").
    import re

    results = store.search("porcelain crown price list", k=5)
    pdf = [r for r in results if r.chunk.source == "price-list.pdf"]
    assert pdf and re.search(r"Porcelain crown:? \$700", pdf[0].chunk.text)


# ---- BM25, tokeniser, PDF row repair ------------------------------------------------


def test_bm25_prefers_rarer_matching_terms():
    index = BM25Index(["the clinic is open", "whitening costs 250", "clinic clinic clinic"])
    scores = index.scores("whitening clinic")
    assert scores[1] == max(scores)  # rare term "whitening" outweighs repeated common "clinic"


def test_bm25_no_overlap_scores_zero():
    assert BM25Index(["alpha beta"]).scores("gamma") == [0.0]


@pytest.mark.parametrize(
    "word, expected",
    [("teeth", "tooth"), ("fillings", "fill"), ("cleaning", "clean"), ("is", "is")],
)
def test_stem(word, expected):
    assert stem(word) == expected


def test_tokenize_drops_stopwords():
    assert tokenize("How much is THE whitening?") == ["whiten"]


def test_repair_table_rows():
    assert repair_table_rows(["Porcelain crown", "$700", "Bridge", "from $1,600", "Note text"]) == [
        "Porcelain crown: $700",
        "Bridge: from $1,600",
        "Note text",
    ]
    assert repair_table_rows(["$5", "$6"]) == ["$5", "$6"]  # nothing sensible to attach to


def test_loads_markdown_and_pdf(tmp_path):
    (tmp_path / "a.md").write_text("## Hours\nOpen 9-5.", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")
    (tmp_path / "list.pdf").write_bytes((DOCS_DIR / "price-list.pdf").read_bytes())
    sources = {c.source for c in load_directory(tmp_path)}
    assert sources == {"a.md", "list.pdf"}


def test_hashing_embedder_is_normalised_and_deterministic():
    e = HashingEmbedder(dim=64)
    a, b = e.embed(["teeth whitening price"]), e.embed(["teeth whitening price"])
    assert np.allclose(a, b)
    assert np.isclose(np.linalg.norm(a[0]), 1.0)
    assert np.allclose(e.embed(["the and of"]), 0.0)  # stopwords only -> zero vector, no NaN
    assert np.allclose(e.embed_query("teeth whitening price"), a[0])


def test_unknown_embedder_name_raises():
    with pytest.raises(ValueError):
        build_embedder("word2vec")


# ---- retrieval quality gate (fails CI if a change makes retrieval worse) ----------------


def test_retrieval_quality_gate():
    keyword = evaluate(make_store("keyword"), CASES)
    hybrid = evaluate(make_store("hybrid"), CASES)
    assert keyword["direct"]["hit@3"] >= 0.90, keyword["direct"]["misses"]
    assert hybrid["all"]["hit@3"] >= 0.80, hybrid["all"]["misses"]
    assert hybrid["all"]["hit@3"] >= keyword["all"]["hit@3"]  # fusion must not hurt


def test_retrieval_cases_point_at_real_files():
    files = {p.name for p in DOCS_DIR.iterdir()}
    for case in CASES:
        assert case["kind"] in {"direct", "paraphrase", "exact"}
        assert set(case["relevant"]) <= files, case["q"]
