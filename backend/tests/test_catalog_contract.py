from __future__ import annotations

import sys
import unittest
from pathlib import Path

import yaml

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.chunking import load_chunks  # noqa: E402


class CatalogContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = yaml.safe_load(
            (REPO_ROOT / "content" / "catalog.yaml").read_text(encoding="utf-8")
        )
        cls.chunks = load_chunks(REPO_ROOT / "content")
        cls.files = {path.stem for path in (REPO_ROOT / "content" / "products").glob("*.md")}

    def test_catalog_and_files_agree(self) -> None:
        slugs = {entry["slug"] for entry in self.catalog["products"]}
        self.assertEqual(slugs, self.files)

    def test_status_matches_catalog(self) -> None:
        expected = {entry["slug"]: entry["status"] for entry in self.catalog["products"]}
        actual = {
            chunk.slug: chunk.metadata["status"]
            for chunk in self.chunks
            if chunk.section == "Fitur"
        }
        self.assertEqual(actual, expected)

    def test_product_names_match_catalog(self) -> None:
        expected = {entry["slug"]: entry["product"] for entry in self.catalog["products"]}
        actual = {
            chunk.slug: chunk.product for chunk in self.chunks if chunk.section == "Fitur"
        }
        self.assertEqual(actual, expected)

    def test_categories_are_declared(self) -> None:
        allowed = {
            "tabungan",
            "deposito",
            "kpr",
            "kta",
            "kartu-kredit",
            "bancassurance",
            "layanan",
        }
        actual = {entry["category"] for entry in self.catalog["products"]}
        self.assertEqual(actual, allowed)


if __name__ == "__main__":
    unittest.main()
