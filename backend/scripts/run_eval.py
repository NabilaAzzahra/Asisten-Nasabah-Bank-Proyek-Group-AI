"""Run the eval set against scope rules and retrieval."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.embeddings import Embedder  # noqa: E402
from app.retrieval import Retriever  # noqa: E402
from app.repo import SupabaseRepo  # noqa: E402
from eval.cases import load_cases  # noqa: E402
from eval.runner import RECALL_BAR, run_eval  # noqa: E402


def _catalog_slugs(path: Path) -> set[str]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {entry["slug"] for entry in payload["products"]}


def _print_report(report) -> None:
    print(
        f"{'case':<8} {'scope':<11} {'allowed':<8} {'gate':<6} "
        f"{'recall':>6} {'prod':>6} {'mrr':>5}  ok"
    )
    print("-" * 66)
    for result in report.results:
        recall = "-" if result.scope == "refuse" else f"{result.recall:.2f}"
        product = "-" if result.scope == "refuse" else f"{result.product_recall:.2f}"
        mrr = "-" if result.scope == "refuse" else f"{result.mrr:.2f}"
        print(
            f"{result.id:<8} {result.scope:<11} "
            f"{'yes' if result.allowed else 'no':<8} "
            f"{'pass' if result.gate_passed else 'fail':<6} "
            f"{recall:>6} {product:>6} {mrr:>5}  "
            f"{'ok' if result.correct else 'FAIL'}"
        )

    print()
    print("SUMMARY")
    print(f"  answered:          {report.answered}/{len(report.answerable)}")
    print(
        f"  recall@{report.k}:         {report.recall:.3f} "
        f"(bar {RECALL_BAR:.2f}: {'PASS' if report.recall_passed else 'FAIL'})"
    )
    print(f"  product recall@{report.k}: {report.product_recall:.3f}")
    print(f"  MRR:               {report.mrr:.3f}")
    print(
        f"  refusals:          {report.refused_correctly}/{len(report.refusals)} "
        f"(rules {report.rule_refusals}, gate {report.gate_refusals}) "
        f"{'PASS' if report.refusal_passed else 'FAIL'}"
    )
    print("  citation:          n/a (generation step)")
    print("  faithfulness:      n/a (generation step)")
    print(f"  RESULT:            {'PASS' if report.passed else 'FAIL'} (retrieval-only)")

    false_refusals = [
        result
        for result in report.answerable
        if not result.allowed
    ]
    missed = [result for result in report.refusals if not result.correct]
    if false_refusals:
        print("\n  Answerable questions blocked by rules:")
        for result in false_refusals:
            print(f"    {result.id}: {result.question}  (rule: {result.reason})")
    if missed:
        print("\n  Refusals that slipped through:")
        for result in missed:
            print(
                f"    {result.id}: {result.question}  "
                f"(allowed={result.allowed}, gate={result.gate_passed}, "
                f"best_dense={result.best_dense:.3f})"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--cases", type=Path, default=REPO_ROOT / "eval" / "cases.yaml")
    parser.add_argument(
        "--json", type=Path, default=None, help="write report JSON to this path"
    )
    parser.add_argument("--no-fail", action="store_true", help="exit 0 even below bars")
    args = parser.parse_args()

    settings = load_settings()
    slugs = _catalog_slugs(settings.content_dir / "catalog.yaml")
    cases = load_cases(args.cases, catalog_slugs=slugs)

    embedder = Embedder(settings.embedding_model, settings.embedding_device)
    repo = SupabaseRepo(settings.supabase_url, settings.supabase_service_key)
    retriever = Retriever(settings, repo, embedder)

    report = run_eval(cases, retriever, k=args.k, cases_path=str(args.cases))
    _print_report(report)

    destination = args.json
    if destination is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = REPO_ROOT / "eval" / "results" / f"run-{stamp}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = report.to_dict()
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    latest = REPO_ROOT / "eval" / "results" / "latest.json"
    latest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n  report: {destination}")

    if report.passed or args.no_fail:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
