"""Measure every baked Product's stored eval cases against the live gate.

Runs each stored case through `check_case` on the live `Retriever` — the same
code the publish probe and post-publish smoke check use — and records
pass/fail at the configured `MIN_DENSE_SIM`. The baked catalog decides which
Products are in scope, so analyst-created rows cannot pad the result.

Exits 1 if any case fails, any Product is missing, or a Product has no eval
cases: an empty set is not proof.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.catalog import load_catalog  # noqa: E402
from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.embeddings import Embedder  # noqa: E402
from app.publish import check_case  # noqa: E402
from app.repo import SupabaseRepo  # noqa: E402
from app.retrieval import Retriever  # noqa: E402


def measure(repo, settings, retriever) -> dict:
    catalog = load_catalog(settings.content_dir)
    products = []

    for slug in sorted(catalog):
        product = repo.get_product(slug)
        if product is None:
            products.append({"slug": slug, "error": "missing_product"})
            continue
        eval_cases = repo.list_eval_cases(product["id"])
        if not eval_cases:
            products.append({"slug": slug, "error": "no_eval_cases"})
            continue
        questions = [
            check_case(retriever, case, settings.max_context_chunks)
            for case in eval_cases
        ]
        failed = [item for item in questions if not item["passed"]]
        products.append(
            {
                "slug": slug,
                "questions": questions,
                "failed": len(failed),
            }
        )

    results = [item for product in products for item in product.get("questions", [])]
    failed_cases = [item for item in results if not item["passed"]]
    errors = [product for product in products if "error" in product]
    return {
        "built_at": datetime.now(timezone.utc).isoformat(),
        "threshold": settings.min_dense_similarity,
        "top_k": settings.max_context_chunks,
        "products": products,
        "totals": {
            "products": len(products),
            "cases": len(results),
            "failed": len(failed_cases),
            "errors": len(errors),
        },
    }


def _print_report(report: dict) -> None:
    threshold = report["threshold"]
    print(f"threshold {threshold:.2f}  top_k {report['top_k']}")
    print(f"{'product':<40} {'cases':>5} {'failed':>6}  result")
    print("-" * 64)
    for product in report["products"]:
        if "error" in product:
            print(f"{product['slug']:<40} {'-':>5} {'-':>6}  ERROR {product['error']}")
            continue
        questions = product["questions"]
        mark = "ok" if product["failed"] == 0 else "FAIL"
        print(
            f"{product['slug']:<40} {len(questions):>5} "
            f"{product['failed']:>6}  {mark}"
        )
        for item in questions:
            if item["passed"]:
                continue
            print(
                f"  {item['reason']:<16} best={item['best_dense_similarity']:.3f} "
                f"expected={item['expected_section']} :: {item['question']}"
            )
            for hit in item["top_hits"]:
                print(
                    f"    top {hit['slug']} / {hit['section']} "
                    f"({hit['similarity']})"
                )
    totals = report["totals"]
    print(
        f"\n{totals['products']} products, {totals['cases']} cases, "
        f"{totals['failed']} failed, {totals['errors']} errors"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", type=Path, default=None, help="write report JSON to this path"
    )
    args = parser.parse_args()

    settings = load_settings()
    embedder = Embedder(settings.embedding_model, settings.embedding_device)
    repo = SupabaseRepo(settings.supabase_url, settings.supabase_service_key)
    retriever = Retriever(settings, repo, embedder)

    report = measure(repo, settings, retriever)
    _print_report(report)

    destination = args.json
    if destination is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = REPO_ROOT / "eval" / "results" / f"gate-{stamp}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n  report: {destination}")

    totals = report["totals"]
    return 1 if totals["failed"] or totals["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
