"""Run the generation audit: answers, citations, faithfulness.

Needs a reachable OmniRoute gateway (OMNIROUTE_URL / OMNIROUTE_KEY) and a built
index. The retrieval eval (`run_eval.py`) needs neither a model nor network.
"""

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
from app.engine import answer_question  # noqa: E402
from app.omniroute import ChatClient  # noqa: E402
from app.retrieval import Retriever  # noqa: E402
from app.repo import SupabaseRepo  # noqa: E402
from eval.cases import load_cases  # noqa: E402
from eval.generation import (  # noqa: E402
    CITATION_BAR,
    FAITHFULNESS_BAR,
    run_generation_eval,
)
from eval.judge import LLMJudge  # noqa: E402


def _catalog_slugs(path: Path) -> set[str]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {entry["slug"] for entry in payload["products"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=REPO_ROOT / "eval" / "cases.yaml")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--no-fail", action="store_true")
    args = parser.parse_args()

    settings = load_settings()
    if not settings.omniroute_key and "localhost" not in settings.omniroute_url:
        print("OMNIROUTE_KEY is empty; the gateway will likely reject the call.")

    cases = load_cases(
        args.cases, catalog_slugs=_catalog_slugs(settings.content_dir / "catalog.yaml")
    )
    if args.limit:
        cases = cases[: args.limit]

    embedder = Embedder(settings.embedding_model, settings.embedding_device)
    repo = SupabaseRepo(settings.supabase_url, settings.supabase_service_key)
    retriever = Retriever(settings, repo, embedder)
    client = ChatClient(
        settings.omniroute_url, settings.omniroute_key, settings.chat_model
    )
    judge_model = settings.eval_model or settings.chat_model
    judge = LLMJudge(client, judge_model)

    def ask(question: str):
        return answer_question(
            question, retriever=retriever, client=client, settings=settings
        )

    print(f"answerer: {settings.chat_model}   judge: {judge_model}")
    print(f"cases: {len(cases)}\n")

    report = run_generation_eval(cases, ask, judge, model=settings.chat_model)

    for result in report.results:
        mark = "ok" if result.correct else "FAIL"
        extra = f"  {result.error}" if result.error else ""
        print(
            f"{result.id:<8} {result.scope:<10} {result.kind:<11} "
            f"cite={str(result.citations_valid):<5} "
            f"faithful={str(result.faithful):<5} {mark}{extra}"
        )

    print("\nSUMMARY")
    print(
        f"  citation correctness: {report.citation_correctness:.3f} "
        f"(bar {CITATION_BAR:.2f})"
    )
    print(
        f"  faithfulness:         {report.faithfulness:.3f} "
        f"(bar {FAITHFULNESS_BAR:.2f})"
    )
    print(f"  refusal accuracy:     {report.refusal_accuracy:.3f}")
    print(f"  provider errors:      {report.errors}")
    print(f"  RESULT:               {'PASS' if report.passed else 'FAIL'}")

    destination = args.json
    if destination is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = REPO_ROOT / "eval" / "results" / f"gen-{stamp}.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
    destination.write_text(payload, encoding="utf-8")
    (REPO_ROOT / "eval" / "results" / "latest-gen.json").write_text(
        payload, encoding="utf-8"
    )
    print(f"\n  report: {destination}")

    return 0 if report.passed or args.no_fail else 1


if __name__ == "__main__":
    raise SystemExit(main())
