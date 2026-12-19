"""Answer pipeline: scope rules → retrieval → gate → prompt → LLM → citations.

Two entry points, same decisions:

- `answer_question` (sync) for the eval and the CLI;
- `stream_answer` (async) for the HTTP/SSE endpoint.

Refusals and gate failures never reach the model. Their text is fixed in
`prompt.py`, so a flaky provider cannot turn a refusal into an answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import AsyncIterator

from .config import Settings
from .omniroute import AsyncChatClient, ChatClient
from .prompt import (
    REFUSAL_SENTENCE,
    UNSUPPORTED_SENTENCE,
    ParsedAnswer,
    build_system_prompt,
    parse_answer,
)
from .retrieval import Retriever, RetrievalResult
from .scope import ScopeDecision, classify_scope

FOLLOW_UP_PREFIXES = (
    "dan ",
    "kalau ",
    "lalu ",
    "terus ",
    "bagaimana dengan ",
    "apa bedanya dengan ",
    "yang tadi",
    "tersebut",
)


@dataclass
class Answer:
    question: str
    text: str
    kind: str  # answer | refused | unsupported
    sources: list[dict] = field(default_factory=list)
    parsed: ParsedAnswer | None = None
    decision: dict | None = None
    model: str | None = None
    gate_passed: bool = False
    best_dense: float = 0.0
    citations_valid: bool = False


@dataclass
class Prepared:
    """Everything decided before the model speaks."""

    question: str
    kind: str  # answer | refused | unsupported
    sources: list[dict]
    prompt: str
    scope: ScopeDecision
    retrieval: RetrievalResult | None
    text: str | None = None  # set for refused/unsupported

    @property
    def gate_passed(self) -> bool:
        return self.retrieval is not None and self.retrieval.gate_passed

    @property
    def best_dense(self) -> float:
        return self.retrieval.best_dense_similarity if self.retrieval else 0.0


def retrieval_query(history: list[dict[str, str]], question: str) -> str:
    """Follow-ups are short and context-dependent; give retrieval the context.

    "Dan yang Prima?" alone retrieves nothing useful. Pairing it with the
    previous user question keeps the query self-contained without letting the
    history drift the answer.
    """
    stripped = question.strip()
    if not history:
        return stripped
    lowered = stripped.lower()
    needs_context = len(stripped.split()) <= 4 or lowered.startswith(
        FOLLOW_UP_PREFIXES
    )
    if not needs_context:
        return stripped
    previous = next(
        (
            message["content"].strip()
            for message in reversed(history)
            if message["role"] == "user"
        ),
        "",
    )
    if not previous:
        return stripped
    return f"{previous} {stripped}"


def prepare(
    question: str,
    *,
    history: list[dict[str, str]],
    retriever: Retriever,
    settings: Settings,
    max_context_chunks: int | None = None,
) -> Prepared:
    decision = classify_scope(question)
    if not decision.allowed:
        return Prepared(
            question=question,
            kind="refused",
            sources=[],
            prompt="",
            scope=decision,
            retrieval=None,
            text=REFUSAL_SENTENCE,
        )

    query = retrieval_query(history, question)
    retrieval = retriever.search(
        query, top_k=max_context_chunks or settings.max_context_chunks
    )
    if not retrieval.gate_passed:
        return Prepared(
            question=question,
            kind="unsupported",
            sources=[],
            prompt="",
            scope=decision,
            retrieval=retrieval,
            text=UNSUPPORTED_SENTENCE,
        )

    sources = [
        {
            "id": chunk.id,
            "text": chunk.text,
            "metadata": chunk.metadata,
            "dense_similarity": chunk.dense_similarity,
        }
        for chunk in retrieval.chunks
    ]
    return Prepared(
        question=question,
        kind="answer",
        sources=sources,
        prompt=build_system_prompt(sources),
        scope=decision,
        retrieval=retrieval,
    )


def conversation_messages(
    history: list[dict[str, str]], question: str, limit: int
) -> list[dict[str, str]]:
    trimmed = history[-limit * 2 :] if limit > 0 else []
    return [*trimmed, {"role": "user", "content": question}]


def citations_valid(text: str, source_count: int) -> bool:
    indices = [int(match) for match in re.findall(r"\[(\d+)\]", text)]
    return bool(indices) and all(1 <= index <= source_count for index in indices)


def answer_question(
    question: str,
    *,
    retriever: Retriever,
    client: ChatClient,
    settings: Settings,
    history: list[dict[str, str]] | None = None,
    max_context_chunks: int | None = None,
) -> Answer:
    history = history or []
    prepared = prepare(
        question,
        history=history,
        retriever=retriever,
        settings=settings,
        max_context_chunks=max_context_chunks,
    )

    if prepared.kind != "answer":
        return Answer(
            question=question,
            text=prepared.text or "",
            kind=prepared.kind,
            parsed=parse_answer(prepared.text or ""),
            gate_passed=prepared.gate_passed,
            best_dense=prepared.best_dense,
        )

    messages = conversation_messages(
        history, question, settings.max_history_turns
    )
    completion = client.complete(
        messages, system=prepared.prompt, temperature=settings.chat_temperature
    )
    return Answer(
        question=question,
        text=completion.text,
        kind="answer",
        sources=prepared.sources,
        parsed=parse_answer(completion.text),
        decision=completion.decision,
        model=completion.model,
        gate_passed=True,
        best_dense=prepared.best_dense,
        citations_valid=citations_valid(completion.text, len(prepared.sources)),
    )


async def stream_answer(
    question: str,
    *,
    retriever: Retriever,
    client: AsyncChatClient,
    settings: Settings,
    history: list[dict[str, str]] | None = None,
) -> AsyncIterator[dict]:
    """Yield UI events: meta, delta*, done (or error)."""
    history = history or []
    prepared = prepare(question, history=history, retriever=retriever, settings=settings)

    meta = {
        "type": "meta",
        "kind": prepared.kind,
        "sources": public_sources(prepared.sources),
        "gate_passed": prepared.gate_passed,
        "best_dense": round(prepared.best_dense, 4),
        "matched_products": prepared.retrieval.mentioned_products
        if prepared.retrieval
        else [],
    }
    yield meta

    if prepared.kind != "answer":
        text = prepared.text or ""
        for piece in _chunks(text):
            yield {"type": "delta", "text": piece}
        yield {
            "type": "done",
            "text": text,
            "kind": prepared.kind,
            "citations": [],
            "citations_valid": False,
            "has_gap": False,
            "model": None,
        }
        return

    messages = [
        {"role": "system", "content": prepared.prompt},
        *conversation_messages(history, question, settings.max_history_turns),
    ]
    parts: list[str] = []
    model: str | None = None
    decision: dict | None = None
    try:
        async for event in client.stream(
            messages, temperature=settings.chat_temperature
        ):
            if event.model:
                model = event.model
            if event.decision:
                decision = event.decision
            if event.delta:
                parts.append(event.delta)
                yield {"type": "delta", "text": event.delta}
            if event.done:
                break
    except Exception as exc:  # provider down mid-stream
        yield {
            "type": "error",
            "message": "Nusa sedang tidak dapat dihubungi. Silakan coba lagi.",
            "detail": str(exc)[:300],
        }
        return

    text = "".join(parts).strip()
    parsed = parse_answer(text)
    yield {
        "type": "done",
        "text": text,
        "kind": "answer",
        "citations": parsed.citations,
        "citations_valid": citations_valid(text, len(prepared.sources)),
        "has_gap": parsed.has_gap,
        "model": model,
        "routing": decision,
    }


def public_sources(sources: list[dict]) -> list[dict]:
    return [
        {
            "index": index,
            "id": source["id"],
            "product": source["metadata"]["product"],
            "section": source["metadata"]["section"],
            "status": source["metadata"].get("status"),
            "effective_date": source["metadata"].get("effective_date"),
            "text": source["text"],
        }
        for index, source in enumerate(sources, start=1)
    ]


def _chunks(text: str, size: int = 24) -> list[str]:
    """Small slices so even fixed sentences arrive as a stream."""
    return [text[i : i + size] for i in range(0, len(text), size)] or [text]
