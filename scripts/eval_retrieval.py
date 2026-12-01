"""Measure retrieval quality: is the right document in the top k results?

Usage:
  python scripts/eval_retrieval.py                          # compare keyword/semantic/hybrid
  python scripts/eval_retrieval.py --embedder fastembed     # with real semantic embeddings
  python scripts/eval_retrieval.py --mode hybrid --show-misses
  python scripts/eval_retrieval.py --embedder fastembed --sweep   # tune hybrid keyword weight

Metrics (per question kind and overall):
  hit@1  - the top result is from a relevant document
  hit@3  - a relevant document is somewhere in the top 3 (what the agent actually sees)
  MRR    - mean reciprocal rank of the first relevant result (1.0 = always first)
No LLM calls, so it's free and fast to run after every retrieval change.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.rag.chunking import load_directory  # noqa: E402
from app.rag.embeddings import build_embedder  # noqa: E402
from app.rag.store import MODES, VectorStore  # noqa: E402

CASES = ROOT / "evals" / "retrieval.yaml"
DOCS = ROOT / "data" / "business"


def first_hit_rank(store: VectorStore, case: dict, k: int) -> int | None:
    for rank, r in enumerate(store.search(case["q"], k=k), start=1):
        if r.chunk.source in case["relevant"]:
            return rank
    return None


def evaluate(store: VectorStore, cases: list[dict], k: int = 3) -> dict:
    """Return {kind: {"n", "hit@1", "hit@3", "mrr", "misses"}} including an "all" entry."""
    groups: dict[str, list[tuple[dict, int | None]]] = {}
    for case in cases:
        rank = first_hit_rank(store, case, k=max(k, 10))
        groups.setdefault(case.get("kind", "all"), []).append((case, rank))
    groups["all"] = [item for kind in list(groups) for item in groups[kind]]

    report = {}
    for kind, items in groups.items():
        n = len(items)
        ranks = [r for _, r in items]
        report[kind] = {
            "n": n,
            "hit@1": sum(r == 1 for r in ranks) / n,
            "hit@3": sum(r is not None and r <= k for r in ranks) / n,
            "mrr": sum(1 / r for r in ranks if r) / n,
            "misses": [c["q"] for c, r in items if r is None or r > k],
        }
    return report


def build_store(mode: str, embedder: str, keyword_weight: float = 1.0) -> VectorStore:
    store = VectorStore(build_embedder(embedder), mode=mode, keyword_weight=keyword_weight)
    store.add(load_directory(DOCS))
    return store


SWEEP_WEIGHTS = (1.0, 0.75, 0.5, 0.35, 0.25, 0.1)


def sweep(embedder: str, cases: list[dict]) -> None:
    """Try several keyword weights for hybrid fusion and print the scores side by side."""
    print(
        f"{'setting':<14}{'direct@3':>9}{'para@3':>8}{'exact@3':>8}{'all@3':>7}{'all@1':>7}{'MRR':>7}"
    )
    base = build_store("hybrid", embedder)  # embed once, then re-weight the same index

    def row(label: str, r: dict) -> None:
        print(
            f"{label:<14}{r['direct']['hit@3']:>9.0%}{r['paraphrase']['hit@3']:>8.0%}"
            f"{r['exact']['hit@3']:>8.0%}{r['all']['hit@3']:>7.0%}{r['all']['hit@1']:>7.0%}"
            f"{r['all']['mrr']:>7.2f}"
        )

    base.mode = "semantic"
    row("semantic only", evaluate(base, cases))
    base.mode = "hybrid"
    for weight in SWEEP_WEIGHTS:
        base.keyword_weight = weight
        row(f"hybrid {weight}", evaluate(base, cases))
    print("\nPick the weight with the best all@3 (then MRR) and set HYBRID_KEYWORD_WEIGHT in .env")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=MODES, help="evaluate one mode (default: all)")
    parser.add_argument("--embedder", default="hashing")
    parser.add_argument("--show-misses", action="store_true")
    parser.add_argument("--sweep", action="store_true", help="tune the hybrid keyword weight")
    args = parser.parse_args()

    cases = yaml.safe_load(CASES.read_text(encoding="utf-8"))
    if args.sweep:
        print(f"{len(cases)} questions, embedder={args.embedder}, hybrid weight sweep\n")
        sweep(args.embedder, cases)
        return 0
    modes = [args.mode] if args.mode else list(MODES)
    print(f"{len(cases)} questions, embedder={args.embedder}\n")
    print(f"{'mode':<10}{'kind':<12}{'n':>4}{'hit@1':>8}{'hit@3':>8}{'MRR':>7}")
    for mode in modes:
        report = evaluate(build_store(mode, args.embedder), cases)
        for kind in ("direct", "paraphrase", "exact", "all"):
            if kind in report:
                r = report[kind]
                print(
                    f"{mode:<10}{kind:<12}{r['n']:>4}{r['hit@1']:>8.0%}{r['hit@3']:>8.0%}{r['mrr']:>7.2f}"
                )
        if args.show_misses and report["all"]["misses"]:
            print("  misses: " + "; ".join(report["all"]["misses"]))
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
