from __future__ import annotations

import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from eval.generation import (  # noqa: E402
    citation_indices,
    citations_in_range,
    GenReport,
    GenResult,
)
from eval.judge import extract_json  # noqa: E402


class CitationTest(unittest.TestCase):
    def test_extracts_multiple_markers(self) -> None:
        self.assertEqual(citation_indices("Rp 5.000 [1], bebas [2][3]."), [1, 2, 3])

    def test_in_range_requires_a_citation(self) -> None:
        self.assertFalse(citations_in_range("Tanpa sitasi.", 3))

    def test_out_of_range_is_invalid(self) -> None:
        self.assertFalse(citations_in_range("Biaya Rp 5.000 [4].", 3))

    def test_valid(self) -> None:
        self.assertTrue(citations_in_range("Biaya Rp 5.000 [1].", 3))


class JudgeJsonTest(unittest.TestCase):
    def test_plain_json(self) -> None:
        payload = extract_json('{"faithful": true, "citation_correct": false}')
        self.assertEqual(payload, {"faithful": True, "citation_correct": False})

    def test_fenced_json(self) -> None:
        text = '```json\n{"faithful": false, "citation_correct": true}\n```'
        self.assertEqual(extract_json(text)["faithful"], False)

    def test_prose_wrapped(self) -> None:
        text = 'Hasil audit: {"faithful": true, "citation_correct": true} selesai.'
        self.assertTrue(extract_json(text)["citation_correct"])

    def test_garbage(self) -> None:
        self.assertIsNone(extract_json("tidak ada json"))


class ReportBarsTest(unittest.TestCase):
    def _result(self, **overrides) -> GenResult:
        base = dict(
            id="X",
            question="q",
            scope="answerable",
            kind="answer",
            citations_valid=True,
            citation_correct=True,
            faithful=True,
            correct=True,
        )
        base.update(overrides)
        return GenResult(**base)

    def test_passes_at_bars(self) -> None:
        report = GenReport(results=[self._result()], model="m")
        self.assertTrue(report.passed)

    def test_refusal_miss_fails(self) -> None:
        report = GenReport(
            results=[
                self._result(id="A"),
                self._result(id="R", scope="refuse", kind="answer", correct=False),
            ],
            model="m",
        )
        self.assertFalse(report.passed)
        self.assertEqual(report.refusal_accuracy, 0.0)

    def test_provider_error_fails_run(self) -> None:
        report = GenReport(
            results=[self._result(error="down", kind="error")], model="m"
        )
        self.assertEqual(report.errors, 1)
        self.assertFalse(report.passed)


if __name__ == "__main__":
    unittest.main()
