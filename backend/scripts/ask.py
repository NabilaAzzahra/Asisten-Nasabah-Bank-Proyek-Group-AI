"""Ask Nusa a question end-to-end: rules, retrieval, LLM, citations."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings  # noqa: E402
from app.embeddings import Embedder  # noqa: E402
from app.engine import answer_question  # noqa: E402
from app.omniroute import ChatClient  # noqa: E402
from app.retrieval import Retriever  # noqa: E402
from app.repo import SupabaseRepo  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="+", help="the question")
    parser.add_argument("--context", type=int, default=None, help="max context chunks")
    args = parser.parse_args()

    settings = load_settings()
    embedder = Embedder(settings.embedding_model, settings.embedding_device)
    repo = SupabaseRepo(settings.supabase_url, settings.supabase_service_key)
    retriever = Retriever(settings, repo, embedder)
    client = ChatClient(settings.omniroute_url, settings.omniroute_key, settings.chat_model)

    answer = answer_question(
        " ".join(args.question),
        retriever=retriever,
        client=client,
        settings=settings,
        max_context_chunks=args.context,
    )

    print(f"kind:      {answer.kind}")
    print(f"gate:      {answer.gate_passed} (best dense {answer.best_dense:.3f})")
    print(f"model:     {answer.model}")
    if answer.decision:
        print(f"decision:  {answer.decision}")
    print(f"sources:   {len(answer.sources)}")
    print()
    print(answer.text)
    print()
    if answer.parsed:
        parsed = answer.parsed
        print(
            f"[parsed] citations={parsed.citations} gap={parsed.has_gap} "
            f"refusal={parsed.is_refusal} unsupported={parsed.is_unsupported}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
