"""Generation audit: are the answers cited, and are they faithful to sources?

Retrieval quality is measured in `runner.py` without a model. This module is the
other half: it runs the full pipeline with an LLM and judges the output.

Two layers, deliberately:

- deterministic: every `[n]` maps to a retrieved source (cheap, objective);
- judged: the answer is faithful to those sources and the citation actually
  supports the claim (needs a model, so the judge model is pinned separately).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .cases import EvalCase
from .judge import LLMJudge

CITATION_BAR = 0.95
FAITHFULNESS_BAR = 0.90


@dataclass
class GenResult:
    id: str
    question: str
    scope: str
    kind: str
    citations_found: list[int] = field(default_factory=list)
    citations_valid: bool = False
    citation_correct: bool = False
    faithful: bool = False
    correct: bool = False
    explanation: str | None = None
    error: str | None = None
    answer: str | None = None

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class GenReport:
    results: list[GenResult] = field(default_factory=list)
    model: str = ""

    @property
    def answerable(self) -> list[GenResult]:
        return [result for result in self.results if result.scope == "answerable"]

    @property
    def refusals(self) -> list[GenResult]:
        return [result for result in self.results if result.scope == "refuse"]

    @property
    def citation_correctness(self) -> float:
        answers = [result for result in self.answerable if result.kind == "answer"]
        if not answers:
            return 0.0
        return sum(
            1
            for result in answers
            if result.citations_valid and result.citation_correct
        ) / len(answers)

    @property
    def faithfulness(self) -> float:
        answers = [
            result
            for result in self.answerable
            if result.kind == "answer" and result.error is None
        ]
        if not answers:
            return 0.0
        return sum(1 for result in answers if result.faithful) / len(answers)

    @property
    def refusal_accuracy(self) -> float:
        if not self.refusals:
            return 1.0
        return sum(1 for result in self.refusals if result.kind == "refused") / len(
            self.refusals
        )

    @property
    def errors(self) -> int:
        return sum(1 for result in self.results if result.error)

    @property
    def passed(self) -> bool:
        return (
            self.errors == 0
            and self.citation_correctness >= CITATION_BAR
            and self.faithfulness >= FAITHFULNESS_BAR
            and self.refusal_accuracy == 1.0
        )

    def to_dict(self) -> dict:
        return {
            "model": self.model,
            "metrics": {
                "answerable_total": len(self.answerable),
                "refusals_total": len(self.refusals),
                "citation_correctness": round(self.citation_correctness, 4),
                "faithfulness": round(self.faithfulness, 4),
                "refusal_accuracy": round(self.refusal_accuracy, 4),
                "errors": self.errors,
            },
            "bars": {
                "citation_correctness": CITATION_BAR,
                "faithfulness": FAITHFULNESS_BAR,
                "refusal_accuracy": 1.0,
                "passed": self.passed,
            },
            "results": [result.to_dict() for result in self.results],
        }


CITATION_RE = re.compile(r"\[(\d+)\]")


def citation_indices(text: str) -> list[int]:
    return [int(match) for match in CITATION_RE.findall(text)]


def citations_in_range(text: str, source_count: int) -> bool:
    indices = citation_indices(text)
    return bool(indices) and all(1 <= index <= source_count for index in indices)


def run_generation_eval(
    cases: list[EvalCase],
    ask,  # callable(question) -> Answer from app.engine
    judge: LLMJudge,
    *,
    model: str,
) -> GenReport:
    report = GenReport(model=model)

    for case in cases:
        try:
            answer = ask(case.question)
        except Exception as exc:  # provider failure: record, don't abort the run
            report.results.append(
                GenResult(
                    id=case.id,
                    question=case.question,
                    scope=case.scope,
                    kind="error",
                    error=str(exc)[:300],
                )
            )
            continue

        result = GenResult(
            id=case.id,
            question=case.question,
            scope=case.scope,
            kind=answer.kind,
            citations_found=citation_indices(answer.text),
            answer=answer.text,
        )

        if case.scope == "refuse":
            result.correct = answer.kind == "refused"
            report.results.append(result)
            continue

        if answer.kind != "answer":
            # Gated or refused an answerable question: counts against both
            # metrics because there is nothing to cite.
            result.correct = False
            report.results.append(result)
            continue

        result.citations_valid = citations_in_range(answer.text, len(answer.sources))
        audit = judge.audit(case.question, answer.text, answer.sources)
        result.citation_correct = audit.citation_correct
        result.faithful = audit.faithful
        result.explanation = audit.explanation
        result.correct = result.citations_valid and result.citation_correct and result.faithful
        report.results.append(result)

    return report


def write_report(report: GenReport) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
