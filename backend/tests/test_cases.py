from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from eval.cases import CaseError, load_cases  # noqa: E402


def write_cases(tmp: Path, body: str) -> Path:
    path = tmp / "cases.yaml"
    path.write_text(body, encoding="utf-8")
    return path


class CaseValidationTest(unittest.TestCase):
    def test_unknown_product_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_cases(
                Path(tmp),
                "cases:\n"
                "  - id: X\n"
                "    scope: answerable\n"
                "    question: q\n"
                "    expected:\n"
                "      products: [tidak-ada]\n",
            )
            with self.assertRaises(CaseError):
                load_cases(path, catalog_slugs={"ada"})

    def test_unknown_section_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_cases(
                Path(tmp),
                "cases:\n"
                "  - id: X\n"
                "    scope: answerable\n"
                "    question: q\n"
                "    expected:\n"
                "      products: [a]\n"
                "      sections: [Harga]\n",
            )
            with self.assertRaises(CaseError):
                load_cases(path)

    def test_unknown_refusal_reason_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_cases(
                Path(tmp),
                "cases:\n"
                "  - id: X\n"
                "    scope: refuse\n"
                "    question: q\n"
                "    reason: karena\n",
            )
            with self.assertRaises(CaseError):
                load_cases(path)

    def test_duplicate_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_cases(
                Path(tmp),
                "cases:\n"
                "  - id: X\n"
                "    scope: refuse\n"
                "    question: a\n"
                "    reason: advice\n"
                "  - id: X\n"
                "    scope: refuse\n"
                "    question: b\n"
                "    reason: advice\n",
            )
            with self.assertRaises(CaseError):
                load_cases(path)

    def test_answerable_requires_products(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = write_cases(
                Path(tmp),
                "cases:\n  - id: X\n    scope: answerable\n    question: q\n",
            )
            with self.assertRaises(CaseError):
                load_cases(path)


if __name__ == "__main__":
    unittest.main()
