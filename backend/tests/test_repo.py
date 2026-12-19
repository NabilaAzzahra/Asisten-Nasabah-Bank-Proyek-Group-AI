from __future__ import annotations

import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.repo import Conflict, NotFound  # noqa: E402
from fakes import FakeRepo  # noqa: E402


class FakeRepoTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = FakeRepo(REPO_ROOT / "content")

    def test_seeds_products_versions_chunks_and_eval_cases(self) -> None:
        products = self.repo.list_products()
        self.assertEqual(len(products), 15)
        self.assertEqual(len(self.repo.list_chunks()), 75)

        product = self.repo.get_product("tabungan-nusantara")
        self.assertIsNotNone(product)
        versions = self.repo.list_versions(product["id"])
        self.assertEqual(len(versions), 1)
        self.assertEqual(versions[0]["status"], "published")
        self.assertIn("## Fitur", versions[0]["markdown"])
        self.assertEqual(len(self.repo.list_eval_cases(product["id"])), 5)

    def test_chunks_match_filters_and_cosine(self) -> None:
        held = self.repo.match_chunks([1.0, 0.0], filters={"slug": "tabungan-nusantara"})
        self.assertEqual(len(held), 5)
        self.assertTrue(all(row["metadata"]["slug"] == "tabungan-nusantara" for row in held))

        version = self.repo.list_versions(
            self.repo.get_product("tabungan-nusantara")["id"]
        )[0]
        self.repo.replace_chunks(
            version["id"],
            [
                {
                    "id": "a",
                    "slug": "tabungan-nusantara",
                    "section": "Fitur",
                    "text": "a",
                    "embedding_text": "a",
                    "bm25_text": "a",
                    "metadata": {"slug": "tabungan-nusantara"},
                    "embedding": [1.0, 0.0],
                },
                {
                    "id": "b",
                    "slug": "tabungan-nusantara",
                    "section": "Biaya",
                    "text": "b",
                    "embedding_text": "b",
                    "bm25_text": "b",
                    "metadata": {"slug": "tabungan-nusantara"},
                    "embedding": [0.0, 1.0],
                },
            ],
        )
        ranked = self.repo.match_chunks([1.0, 0.0], k=1)
        self.assertEqual(ranked[0]["id"], "a")
        self.assertAlmostEqual(ranked[0]["similarity"], 1.0)

    def test_versions_and_holdings(self) -> None:
        product = self.repo.create_product(
            slug="new-product", product="New", code="BNS-NEW", category="tabungan"
        )
        draft = self.repo.create_version(
            product_id=product["id"], version=1, markdown="## Fitur\n"
        )
        self.assertEqual(draft["status"], "draft")
        published = self.repo.update_version(draft["id"], {"status": "published"})
        self.assertIsNotNone(published["published_at"])

        self.repo.add_holding(
            user_id="user-1",
            slug="tabungan-nusantara",
            account_no="8123456789",
            opened_at="2026-01-01T00:00:00+00:00",
        )
        self.assertEqual(len(self.repo.list_holdings("user-1")), 1)
        self.assertEqual(self.repo.list_holdings("user-2"), [])

    def test_invariants_match_the_database(self) -> None:
        product = self.repo.get_product("tabungan-nusantara")
        self.assertIsNotNone(product)
        with self.assertRaises(ValueError):
            self.repo.create_product(
                slug="tabungan-nusantara",
                product="Duplicate",
                code="BNS-DUP",
                category="tabungan",
            )

        draft = self.repo.create_version(
            product_id=product["id"], version=2, markdown="## Fitur\n"
        )
        with self.assertRaises(ValueError):
            self.repo.update_version(draft["id"], {"status": "published"})
        with self.assertRaises(NotFound):
            self.repo.update_version("missing", {})

    def test_duplicate_product_code_is_rejected(self) -> None:
        self.repo.create_product(
            slug="code-one",
            product="One",
            code="BNS-DUP-1",
            category="tabungan",
        )
        with self.assertRaises(Conflict):
            self.repo.create_product(
                slug="code-two",
                product="Two",
                code="bns-dup-1",
                category="tabungan",
            )
        self.assertIsNone(self.repo.get_product("code-two"))

    def test_product_update_rejects_a_duplicate_code(self) -> None:
        first = self.repo.create_product(
            slug="code-first",
            product="First",
            code="BNS-FIRST-1",
            category="tabungan",
        )
        second = self.repo.create_product(
            slug="code-second",
            product="Second",
            code="BNS-SECOND-1",
            category="tabungan",
        )
        with self.assertRaises(Conflict):
            self.repo.update_product(
                second["id"],
                product="Second",
                code="BNS-FIRST-1",
                category="tabungan",
                status="active",
            )
        self.assertEqual(
            self.repo.get_product_by_id(second["id"])["code"], "BNS-SECOND-1"
        )
        self.assertEqual(
            self.repo.get_product_by_id(first["id"])["code"], "BNS-FIRST-1"
        )

    def test_config_has_supabase_keys_without_credentials(self) -> None:
        settings = load_settings()
        self.assertTrue(settings.supabase_url.startswith("http"))
        self.assertTrue(settings.supabase_jwks_url.endswith("/jwks.json"))


if __name__ == "__main__":
    unittest.main()
