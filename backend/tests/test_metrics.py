from __future__ import annotations

import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from eval.cases import EvalCase, Expected  # noqa: E402
from eval.metrics import expected_pairs, retrieval_score  # noqa: E402


def answerable(products: tuple[str, ...], sections: tuple[str, ...]) -> EvalCase:
    return EvalCase(
        id="T",
        scope="answerable",
        question="q",
        expected=Expected(products=products, sections=sections),
    )


class MetricsTest(unittest.TestCase):
    def test_expected_pairs_is_product_times_section(self) -> None:
        case = answerable(("a", "b"), ("Fitur", "Biaya"))
        self.assertEqual(len(expected_pairs(case)), 4)

    def test_full_recall_when_all_pairs_present(self) -> None:
        case = answerable(("a", "b"), ("Fitur", "Biaya"))
        refs = [("a", "Fitur"), ("b", "Fitur"), ("a", "Biaya"), ("b", "Biaya")]
        recall, product_recall, mrr = retrieval_score(case, refs, k=5)
        self.assertEqual(recall, 1.0)
        self.assertEqual(product_recall, 1.0)
        self.assertEqual(mrr, 1.0)

    def test_partial_recall(self) -> None:
        case = answerable(("a", "b"), ("Fitur", "Biaya"))
        refs = [("a", "Fitur"), ("b", "Fitur"), ("a", "Biaya")]
        recall, product_recall, _ = retrieval_score(case, refs, k=5)
        self.assertEqual(recall, 0.75)
        self.assertEqual(product_recall, 1.0)

    def test_section_mismatch_counts_as_miss(self) -> None:
        case = answerable(("a",), ("Biaya",))
        recall, _, _ = retrieval_score(case, [("a", "Fitur")], k=5)
        self.assertEqual(recall, 0.0)

    def test_mrr_uses_first_matching_rank(self) -> None:
        case = answerable(("a",), ("Biaya",))
        refs = [("x", "Fitur"), ("a", "Biaya")]
        _, _, mrr = retrieval_score(case, refs, k=5)
        self.assertEqual(mrr, 0.5)

    def test_product_only_case(self) -> None:
        case = answerable(("a",), ())
        recall, product_recall, mrr = retrieval_score(case, [("a", "Simulasi")], k=5)
        self.assertEqual(recall, 1.0)
        self.assertEqual(product_recall, 1.0)
        self.assertEqual(mrr, 1.0)

    def test_empty_refs_score_zero(self) -> None:
        case = answerable(("a",), ("Biaya",))
        self.assertEqual(retrieval_score(case, [], k=5), (0.0, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
