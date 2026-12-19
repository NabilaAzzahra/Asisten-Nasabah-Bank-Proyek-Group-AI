from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.catalog import load_catalog  # noqa: E402
from app.config import REPO_ROOT, load_settings  # noqa: E402
from fakes import FakeRepo  # noqa: E402
from measure_gate import measure  # noqa: E402


class AnyRetriever:
    """Return every stored chunk for every question, so each case matches."""

    def __init__(self, chunks: list[dict]) -> None:
        self._chunks = [
            SimpleNamespace(metadata=row["metadata"], dense_similarity=1.0)
            for row in chunks
        ]

    def search(self, question: str, top_k: int = 8):
        return SimpleNamespace(
            chunks=self._chunks,
            gate_passed=True,
            best_dense_similarity=1.0,
        )


class MissingProductRepo(FakeRepo):
    def get_product(self, slug: str):
        return None


class MeasureGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = FakeRepo(REPO_ROOT / "content")
        self.settings = replace(
            load_settings(), content_dir=REPO_ROOT / "content"
        )

    def test_measures_every_baked_product_and_case(self) -> None:
        report = measure(
            self.repo, self.settings, AnyRetriever(self.repo.list_chunks())
        )
        self.assertEqual(
            report["totals"]["products"],
            len(load_catalog(REPO_ROOT / "content")),
        )
        self.assertEqual(report["totals"]["cases"], 76)
        self.assertEqual(report["totals"]["failed"], 0)
        self.assertEqual(report["totals"]["errors"], 0)

    def test_missing_product_is_an_error_not_a_pass(self) -> None:
        repo = MissingProductRepo(REPO_ROOT / "content")
        report = measure(repo, self.settings, AnyRetriever([]))
        self.assertEqual(report["totals"]["cases"], 0)
        self.assertEqual(
            report["totals"]["errors"],
            len(load_catalog(REPO_ROOT / "content")),
        )


if __name__ == "__main__":
    unittest.main()
