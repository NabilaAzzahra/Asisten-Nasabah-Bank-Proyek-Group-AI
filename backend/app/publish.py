"""Publish gate: validate, embed, probe retrieval, then publish atomically.

The probe rebuilds the retriever over the draft's chunks *in memory*, so a
failing gate writes nothing except the eval cases it had to create. A
Publication needs both a hit in the chat top-k and a passing Retrieval Gate;
the expected Chunk ranking well is not enough on its own.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .chunking import CorpusError, chunk_markdown
from .config import Settings
from .eval_cases import availability_case, eval_case
from .ingestion import validate_draft
from .repo import Repository
from .retrieval import Retriever


class _ProbeRepo:
    """Read-only chunk view for the pre-publish retrieval probe."""

    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        self._chunks = chunks

    def list_chunks(
        self, product_version_id: str | None = None
    ) -> list[dict[str, Any]]:
        if product_version_id is None:
            return self._chunks
        return [
            chunk
            for chunk in self._chunks
            if chunk.get("product_version_id") == product_version_id
        ]

    def match_chunks(
        self,
        query_embedding: list[float],
        *,
        k: int = 8,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        filters = filters or {}
        rows = [
            chunk
            for chunk in self._chunks
            if all(
                chunk["metadata"].get(key) == value
                for key, value in filters.items()
            )
        ]
        scored = [
            {**chunk, "similarity": _cosine(query_embedding, chunk.get("embedding"))}
            for chunk in rows
        ]
        scored.sort(key=lambda row: (-row["similarity"], row["id"]))
        return scored[:k]


def _cosine(left: list[float] | None, right: list[float] | None) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(
        sum(b * b for b in right)
    )
    return dot / norm if norm else 0.0


@dataclass
class GateResult:
    errors: list[dict[str, Any]] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)

    @property
    def failures(self) -> list[str]:
        return [item["question"] for item in self.questions if not item["passed"]]

    @property
    def ok(self) -> bool:
        return (
            not self.errors
            and bool(self.questions)
            and not self.failures
        )


def _rows(
    version: dict[str, Any], product: dict[str, Any], embedder
) -> list[dict[str, Any]]:
    """Chunk the draft, then serve the Product row's identity and status."""
    chunks = chunk_markdown(
        version["markdown"],
        product["slug"],
        f"draft v{version['version']}",
    )
    name = product["product"]
    embedding_texts = [
        f"{name} — {chunk.section}\n\n{chunk.text}" for chunk in chunks
    ]
    embeddings = embedder.encode_passages(embedding_texts)
    identity = {
        "slug": product["slug"],
        "product": name,
        "code": product["code"],
        "category": product["category"],
        "status": product["status"],
    }
    return [
        {
            "id": chunk.id,
            "slug": product["slug"],
            "section": chunk.section,
            "text": chunk.text,
            "embedding_text": embedding_text,
            "bm25_text": f"{name} {chunk.section} {chunk.text}",
            "metadata": {**chunk.metadata, **identity},
            "embedding": embedding,
        }
        for chunk, embedding_text, embedding in zip(
            chunks, embedding_texts, embeddings
        )
    ]


def _ensure_eval_cases(
    repo: Repository,
    product: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    persist: bool,
) -> list[dict[str, Any]]:
    """Return the Product's eval cases, adding one per uncovered Section.

    A Discontinued Product also gets one availability case. Only a
    Publication persists them; Preview uses the same list in memory.
    """
    cases = repo.list_eval_cases(product["id"])
    covered = {case["expected_section"] for case in cases}
    missing = [
        eval_case(row["section"], product["product"], product["slug"])
        for row in rows
        if row["section"] not in covered
    ]
    if product.get("status") == "discontinued":
        availability = availability_case(product["product"], product["slug"])
        if not any(case["question"] == availability["question"] for case in cases):
            missing.append(availability)
    if not persist:
        return cases + missing
    return cases + [
        repo.add_eval_case(product_id=product["id"], **case) for case in missing
    ]


def check_case(
    retriever: Retriever, case: dict[str, Any], top_k: int
) -> dict[str, Any]:
    """Run one eval case through `retriever` and describe the outcome."""
    result = retriever.search(case["question"], top_k=top_k)
    found = any(
        chunk.metadata.get("slug") == case["expected_slug"]
        and chunk.metadata.get("section") == case["expected_section"]
        for chunk in result.chunks
    )
    if not found:
        reason = "no_chunk"
    elif not result.gate_passed:
        reason = "below_threshold"
    else:
        reason = None
    return {
        "question": case["question"],
        "expected_slug": case["expected_slug"],
        "expected_section": case["expected_section"],
        "passed": found and result.gate_passed,
        "reason": reason,
        "top_hits": [
            {
                "slug": chunk.metadata.get("slug"),
                "section": chunk.metadata.get("section"),
                "similarity": (
                    round(chunk.dense_similarity, 4)
                    if chunk.dense_similarity is not None
                    else None
                ),
            }
            for chunk in result.chunks[:3]
        ],
        "best_dense_similarity": round(result.best_dense_similarity, 4),
    }


def smoke_check(
    repo: Repository,
    settings: Settings,
    retriever: Retriever,
    product: dict[str, Any],
) -> dict[str, Any]:
    """Re-run the Product's eval cases through the live retriever."""
    cases = repo.list_eval_cases(product["id"])
    results = [
        check_case(retriever, case, settings.max_context_chunks) for case in cases
    ]
    failed = [item["question"] for item in results if not item["passed"]]
    return {
        "product": product["slug"],
        "ok": bool(results) and not failed,
        "questions": len(results),
        "failed": failed,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def run_gate(
    repo: Repository,
    settings: Settings,
    embedder,
    version: dict[str, Any],
    product: dict[str, Any],
    *,
    persist_cases: bool = False,
) -> GateResult:
    """Check the draft; a Publication also persists the eval cases it created."""
    document_id = version.get("source_document_id")
    document = repo.get_source_document(document_id) if document_id else None
    page_count = document["page_count"] if document else None

    errors = validate_draft(version["markdown"], product["slug"], page_count)
    if errors:
        return GateResult(errors=errors)

    try:
        rows = _rows(version, product, embedder)
    except CorpusError as exc:
        return GateResult(errors=[{"code": "structure", "message": str(exc)}])

    cases = _ensure_eval_cases(
        repo, product, rows, persist=persist_cases
    )
    if not cases:
        return GateResult(
            errors=[
                {
                    "code": "no_eval_cases",
                    "message": "Tidak ada pertanyaan uji untuk produk ini.",
                }
            ],
            rows=rows,
        )

    base = [
        chunk
        for chunk in repo.list_chunks()
        if chunk["metadata"].get("slug") != product["slug"]
    ]
    probe = Retriever(settings, _ProbeRepo(base + rows), embedder)

    questions: list[dict[str, Any]] = []
    for case in cases:
        questions.append(
            check_case(probe, case, settings.max_context_chunks)
        )
    return GateResult(questions=questions, rows=rows)

