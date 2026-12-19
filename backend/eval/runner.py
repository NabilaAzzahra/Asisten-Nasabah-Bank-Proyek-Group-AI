"""Deterministic eval: scope rules + retrieval, no LLM.

Generation quality (citation correctness, faithfulness) needs a model, so it
lives in `eval/generation.py` behind its own script. This module stays cheap and
reproducible: same index, same answers, every run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.retrieval import Retriever
from app.scope import classify_scope

from .cases import EvalCase
from .metrics import retrieval_score

RECALL_BAR = 0.90


@dataclass
class EvalResult:
    id: str
    question: str
    scope: str
    allowed: bool
    gate_passed: bool
    best_dense: float
    recall: float = 0.0
    product_recall: float = 0.0
    mrr: float = 0.0
    correct: bool = False
    reason: str | None = None
    top: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "scope": self.scope,
            "question": self.question,
            "allowed": self.allowed,
            "reason": self.reason,
            "gate_passed": self.gate_passed,
            "best_dense": round(self.best_dense, 4),
            "top": self.top,
            "recall": round(self.recall, 4),
            "product_recall": round(self.product_recall, 4),
            "mrr": round(self.mrr, 4),
            "correct": self.correct,
        }


@dataclass
class EvalReport:
    k: int
    cases_path: str
    answerable: list[EvalResult] = field(default_factory=list)
    refusals: list[EvalResult] = field(default_factory=list)
    results: list[EvalResult] = field(default_factory=list)

    @property
    def answered(self) -> int:
        return sum(1 for result in self.answerable if result.allowed and result.gate_passed)

    @property
    def recall(self) -> float:
        if not self.answerable:
            return 0.0
        return sum(result.recall for result in self.answerable) / len(self.answerable)

    @property
    def product_recall(self) -> float:
        if not self.answerable:
            return 0.0
        return sum(result.product_recall for result in self.answerable) / len(
            self.answerable
        )

    @property
    def mrr(self) -> float:
        if not self.answerable:
            return 0.0
        return sum(result.mrr for result in self.answerable) / len(self.answerable)

    @property
    def refused_correctly(self) -> int:
        return sum(1 for result in self.refusals if result.correct)

    @property
    def rule_refusals(self) -> int:
        return sum(1 for result in self.refusals if not result.allowed)

    @property
    def gate_refusals(self) -> int:
        return sum(
            1
            for result in self.refusals
            if result.allowed and not result.gate_passed
        )

    @property
    def recall_passed(self) -> bool:
        return self.recall >= RECALL_BAR

    @property
    def refusal_passed(self) -> bool:
        return self.refused_correctly == len(self.refusals)

    @property
    def passed(self) -> bool:
        return self.recall_passed and self.refusal_passed

    def to_dict(self) -> dict:
        return {
            "built_at": datetime.now(timezone.utc).isoformat(),
            "cases_path": self.cases_path,
            "k": self.k,
            "metrics": {
                "answerable_total": len(self.answerable),
                "answered": self.answered,
                "recall_at_k": round(self.recall, 4),
                "product_recall_at_k": round(self.product_recall, 4),
                "mrr": round(self.mrr, 4),
                "refusals_total": len(self.refusals),
                "refused_correctly": self.refused_correctly,
                "rule_refusals": self.rule_refusals,
                "gate_refusals": self.gate_refusals,
                "citation_correctness": None,
                "faithfulness": None,
            },
            "bars": {
                "recall_at_k": RECALL_BAR,
                "refusal_accuracy": "all",
                "passed": self.passed,
            },
            "cases": [result.to_dict() for result in self.results],
        }


def run_eval(
    cases: list[EvalCase],
    retriever: Retriever,
    k: int = 5,
    cases_path: str = "",
) -> EvalReport:
    report = EvalReport(k=k, cases_path=cases_path)

    for case in cases:
        decision = classify_scope(case.question)
        retrieval = retriever.search(case.question, top_k=k)
        top = [
            {"slug": chunk.metadata["slug"], "section": chunk.metadata["section"]}
            for chunk in retrieval.chunks
        ]

        result = EvalResult(
            id=case.id,
            question=case.question,
            scope=case.scope,
            allowed=decision.allowed,
            gate_passed=retrieval.gate_passed,
            best_dense=retrieval.best_dense_similarity,
            reason=decision.reason,
            top=top,
        )

        if case.scope == "answerable":
            refs = [(entry["slug"], entry["section"]) for entry in top]
            result.recall, result.product_recall, result.mrr = retrieval_score(
                case, refs, k=k
            )
            result.correct = (
                decision.allowed
                and retrieval.gate_passed
                and result.recall == 1.0
            )
            report.answerable.append(result)
        else:
            result.correct = (not decision.allowed) or (not retrieval.gate_passed)
            report.refusals.append(result)

        report.results.append(result)

    return report
