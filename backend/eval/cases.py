"""Load and validate eval/cases.yaml against the product catalog."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

VALID_SECTIONS = ("Fitur", "Syarat & Ketentuan", "Biaya", "Simulasi", "Cara Pengajuan")
VALID_SCOPES = ("answerable", "refuse")
REFUSAL_REASONS = (
    "account_data",
    "transaction",
    "advice",
    "complaint",
    "out_of_corpus",
    "application_status",
)


class CaseError(ValueError):
    pass


@dataclass(frozen=True)
class Expected:
    products: tuple[str, ...]
    sections: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvalCase:
    id: str
    scope: str
    question: str
    expected: Expected | None = None
    reason: str | None = None
    notes: str | None = None


def load_cases(
    path: Path, catalog_slugs: set[str] | None = None
) -> list[EvalCase]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise CaseError(f"{path}: expected a 'cases' list")

    cases: list[EvalCase] = []
    seen: set[str] = set()

    for raw in payload["cases"]:
        if not isinstance(raw, dict):
            raise CaseError(f"{path}: case entries must be mappings")
        case_id = str(raw.get("id", "")).strip()
        scope = str(raw.get("scope", "")).strip()
        question = str(raw.get("question", "")).strip()

        if not case_id or not question:
            raise CaseError(f"{path}: every case needs id and question")
        if case_id in seen:
            raise CaseError(f"{path}: duplicate id {case_id!r}")
        seen.add(case_id)
        if scope not in VALID_SCOPES:
            raise CaseError(f"{case_id}: scope must be one of {VALID_SCOPES}")

        if scope == "answerable":
            expected_raw = raw.get("expected") or {}
            products = tuple(expected_raw.get("products") or ())
            sections = tuple(expected_raw.get("sections") or ())
            if not products:
                raise CaseError(f"{case_id}: answerable case needs expected.products")
            if catalog_slugs is not None:
                unknown = set(products) - catalog_slugs
                if unknown:
                    raise CaseError(f"{case_id}: unknown products {sorted(unknown)}")
            bad_sections = set(sections) - set(VALID_SECTIONS)
            if bad_sections:
                raise CaseError(f"{case_id}: unknown sections {sorted(bad_sections)}")
            cases.append(
                EvalCase(
                    id=case_id,
                    scope=scope,
                    question=question,
                    expected=Expected(products=products, sections=sections),
                    notes=raw.get("notes"),
                )
            )
        else:
            reason = str(raw.get("reason", "")).strip()
            if reason not in REFUSAL_REASONS:
                raise CaseError(f"{case_id}: reason must be one of {REFUSAL_REASONS}")
            cases.append(
                EvalCase(
                    id=case_id,
                    scope=scope,
                    question=question,
                    reason=reason,
                    notes=raw.get("notes"),
                )
            )

    if not cases:
        raise CaseError(f"{path}: no cases found")
    return cases
