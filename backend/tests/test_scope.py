from __future__ import annotations

import sys
import unittest
from pathlib import Path

import yaml

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.scope import classify_scope  # noqa: E402
from eval.cases import load_cases  # noqa: E402


class ScopeAgainstEvalSetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        catalog = yaml.safe_load(
            (REPO_ROOT / "content" / "catalog.yaml").read_text(encoding="utf-8")
        )
        slugs = {entry["slug"] for entry in catalog["products"]}
        cls.cases = load_cases(REPO_ROOT / "eval" / "cases.yaml", catalog_slugs=slugs)

    def test_every_refusal_case_is_refused(self) -> None:
        missed = [
            case.id
            for case in self.cases
            if case.scope == "refuse" and classify_scope(case.question).allowed
        ]
        self.assertEqual(missed, [])

    def test_every_answerable_case_is_allowed(self) -> None:
        blocked = [
            (case.id, classify_scope(case.question).reason)
            for case in self.cases
            if case.scope == "answerable" and not classify_scope(case.question).allowed
        ]
        self.assertEqual(blocked, [])


class ScopeBoundaryTest(unittest.TestCase):
    def test_saldo_minimum_is_in_scope(self) -> None:
        self.assertTrue(classify_scope("Berapa saldo minimum Tabungan Nusantara?").allowed)

    def test_product_limit_without_possessive_is_in_scope(self) -> None:
        self.assertTrue(
            classify_scope("Berapa limit Kartu Kredit Nusantara Platinum?").allowed
        )

    def test_account_limit_is_out_of_scope(self) -> None:
        decision = classify_scope("Berapa limit kartu kredit saya?")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "account_data")

    def test_transfer_action_is_out_of_scope(self) -> None:
        self.assertFalse(classify_scope("Tolong transfer Rp 1 juta ke Budi").allowed)

    def test_fee_question_is_not_advice(self) -> None:
        self.assertTrue(classify_scope("Berapa biaya administrasi Tabungan Nusantara?").allowed)


if __name__ == "__main__":
    unittest.main()
