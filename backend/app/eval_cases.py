"""Deterministic eval cases: one per Section, plus availability for Discontinued."""

from __future__ import annotations


def eval_question(section: str, product_name: str) -> str:
    return f"Apa {section.lower()} {product_name}?"


def eval_case(section: str, product_name: str, slug: str) -> dict[str, str]:
    return {
        "question": eval_question(section, product_name),
        "expected_slug": slug,
        "expected_section": section,
    }


def availability_case(product_name: str, slug: str) -> dict[str, str]:
    """A Discontinued Product must be asked about, not just described.

    Targets `Fitur`, which carries the not-accepting-new-accounts note.
    """
    return {
        "question": f"Apakah {product_name} masih tersedia?",
        "expected_slug": slug,
        "expected_section": "Fitur",
    }
