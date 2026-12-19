"""Query the index from the terminal. Retrieval only; no LLM call."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings  # noqa: E402
from app.embeddings import Embedder  # noqa: E402
from app.retrieval import Retriever  # noqa: E402
from app.repo import SupabaseRepo  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--product", help="filter by product slug")
    parser.add_argument("--category", help="filter by category")
    parser.add_argument("--status", choices=("active", "discontinued"))
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    settings = load_settings()
    embedder = Embedder(settings.embedding_model, settings.embedding_device)
    repo = SupabaseRepo(settings.supabase_url, settings.supabase_service_key)
    retriever = Retriever(settings, repo, embedder)

    filters = {
        key: value
        for key, value in (
            ("slug", args.product),
            ("category", args.category),
            ("status", args.status),
        )
        if value
    }
    result = retriever.search(args.query, filters=filters, top_k=args.top_k)

    if args.json:
        print(
            json.dumps(
                {
                    "query": result.query,
                    "gate_passed": result.gate_passed,
                    "best_dense_similarity": round(result.best_dense_similarity, 4),
                    "filters": result.filters,
                    "mentioned_products": result.mentioned_products,
                    "chunks": [
                        {
                            "id": chunk.id,
                            "product": chunk.metadata["product"],
                            "section": chunk.metadata["section"],
                            "status": chunk.metadata["status"],
                            "dense": round(chunk.dense_similarity or 0.0, 4),
                            "bm25": round(chunk.bm25_score, 3),
                            "rrf": round(chunk.rrf_score, 6),
                        }
                        for chunk in result.chunks
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print(f"query: {result.query}")
    print(
        f"gate: {'PASS' if result.gate_passed else 'FAIL'} "
        f"(best dense {result.best_dense_similarity:.3f}, "
        f"threshold {settings.min_dense_similarity:.2f})"
    )
    print(f"filters: {result.filters or '-'}")
    print(f"mentioned: {', '.join(result.mentioned_products) or '-'}")
    print()
    for rank, chunk in enumerate(result.chunks, start=1):
        dense = f"{chunk.dense_similarity:.3f}" if chunk.dense_similarity is not None else "-"
        print(
            f"{rank:>2}. {chunk.metadata['product']} / {chunk.metadata['section']}"
            f"  [dense {dense} | bm25 {chunk.bm25_score:.2f} | rrf {chunk.rrf_score:.4f}]"
        )
        print(f"    {chunk.id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
