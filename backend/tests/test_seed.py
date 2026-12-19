from __future__ import annotations

import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.seed import seed_baked_products, seed_products  # noqa: E402
from fakes import FakeRepo  # noqa: E402

CONTENT = REPO_ROOT / "content"


class StubEmbedder:
    def encode_passages(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]


class SeedTest(unittest.TestCase):
    def test_empty_repo_gets_products_versions_chunks_and_eval_cases(self) -> None:
        repo = FakeRepo(CONTENT, seed=False)
        counts = seed_products(repo, CONTENT, StubEmbedder())

        self.assertEqual(
            counts,
            {"products": 15, "versions": 15, "chunks": 75, "eval_cases": 76},
        )
        self.assertEqual(len(repo.list_products()), 15)
        self.assertEqual(len(repo.list_chunks()), 75)
        product = repo.get_product("tabungan-nusantara")
        self.assertEqual(len(repo.list_versions(product["id"])), 1)
        self.assertEqual(len(repo.list_eval_cases(product["id"])), 5)
        discontinued = repo.get_product("tabungan-nusantara-klasik")
        cases = repo.list_eval_cases(discontinued["id"])
        self.assertEqual(len(cases), 6)
        self.assertTrue(any("masih tersedia?" in case["question"] for case in cases))
        self.assertIsNotNone(repo.list_chunks()[0]["embedding"])

    def test_second_run_is_a_no_op(self) -> None:
        repo = FakeRepo(CONTENT, seed=False)
        seed_products(repo, CONTENT, StubEmbedder())
        counts = seed_products(repo, CONTENT, StubEmbedder())
        self.assertEqual(
            counts,
            {"products": 0, "versions": 0, "chunks": 0, "eval_cases": 0},
        )
        self.assertEqual(len(repo.list_products()), 15)

    def test_seed_baked_products_leaves_a_complete_seed_untouched(self) -> None:
        repo = FakeRepo(CONTENT)
        before = {row["slug"]: row["id"] for row in repo.list_products()}

        self.assertEqual(seed_baked_products(repo, CONTENT, StubEmbedder()), [])
        self.assertEqual(
            {row["slug"]: row["id"] for row in repo.list_products()}, before
        )

    def test_seed_baked_products_rebuilds_a_product_missing_chunks(self) -> None:
        repo = FakeRepo(CONTENT)
        product = repo.get_product("tabungan-nusantara")
        version = repo.list_versions(product["id"])[0]
        repo.replace_chunks(version["id"], [])

        repaired = seed_baked_products(repo, CONTENT, StubEmbedder())

        self.assertEqual(repaired, ["tabungan-nusantara"])
        rebuilt = repo.get_product("tabungan-nusantara")
        self.assertNotEqual(rebuilt["id"], product["id"])
        served = repo.list_versions(rebuilt["id"])
        self.assertEqual(len(served), 1)
        self.assertEqual(len(repo.list_chunks(served[0]["id"])), 5)
        self.assertEqual(len(repo.list_eval_cases(rebuilt["id"])), 5)

    def test_seed_baked_products_rebuilds_a_product_missing_an_eval_case(self) -> None:
        repo = FakeRepo(CONTENT)
        product = repo.get_product("tabungan-nusantara")
        repo.remove_eval_case(repo.list_eval_cases(product["id"])[0]["id"])

        self.assertEqual(
            seed_baked_products(repo, CONTENT, StubEmbedder()),
            ["tabungan-nusantara"],
        )
        rebuilt = repo.get_product("tabungan-nusantara")
        self.assertEqual(len(repo.list_eval_cases(rebuilt["id"])), 5)

    def test_seed_baked_products_repairs_a_missing_availability_case(self) -> None:
        repo = FakeRepo(CONTENT)
        product = repo.get_product("tabungan-nusantara-klasik")
        availability = next(
            case
            for case in repo.list_eval_cases(product["id"])
            if "masih tersedia?" in case["question"]
        )
        repo.remove_eval_case(availability["id"])

        self.assertEqual(
            seed_baked_products(repo, CONTENT, StubEmbedder()),
            ["tabungan-nusantara-klasik"],
        )
        rebuilt = repo.get_product("tabungan-nusantara-klasik")
        cases = repo.list_eval_cases(rebuilt["id"])
        self.assertEqual(len(cases), 6)
        self.assertTrue(
            any("masih tersedia?" in case["question"] for case in cases)
        )

    def test_repair_keeps_analyst_edits_and_holdings(self) -> None:
        repo = FakeRepo(CONTENT)
        repo.add_holding(
            user_id="user-1",
            slug="tabungan-nusantara",
            account_no="8123456789",
            opened_at="2026-01-01T00:00:00+00:00",
        )
        product = repo.get_product("tabungan-nusantara")
        repo.update_product(
            product["id"],
            product="Tabungan Nusantara Plus",
            code="BNS-NEW",
            category="tabungan",
            status="discontinued",
        )
        repo.replace_chunks(repo.list_versions(product["id"])[0]["id"], [])

        self.assertEqual(
            seed_baked_products(repo, CONTENT, StubEmbedder()),
            ["tabungan-nusantara"],
        )

        rebuilt = repo.get_product("tabungan-nusantara")
        self.assertEqual(rebuilt["product"], "Tabungan Nusantara Plus")
        self.assertEqual(rebuilt["code"], "BNS-NEW")
        self.assertEqual(rebuilt["status"], "discontinued")
        self.assertEqual(len(repo.list_holdings("user-1")), 1)
        version = repo.list_versions(rebuilt["id"])[0]
        self.assertTrue(
            all(
                chunk["metadata"]["product"] == "Tabungan Nusantara Plus"
                for chunk in repo.list_chunks(version["id"])
            )
        )
        cases = repo.list_eval_cases(rebuilt["id"])
        self.assertEqual(len(cases), 6)
        self.assertTrue(all(case["expected_slug"] == rebuilt["slug"] for case in cases))

    def test_seed_baked_products_rebuilds_a_bare_product_row(self) -> None:
        repo = FakeRepo(CONTENT)
        product = repo.get_product("tabungan-nusantara")
        repo.delete_product(product["id"])
        repo.create_product(
            slug=product["slug"],
            product=product["product"],
            code=product["code"],
            category=product["category"],
        )

        self.assertIn(
            "tabungan-nusantara",
            seed_baked_products(repo, CONTENT, StubEmbedder()),
        )
        rebuilt = repo.get_product("tabungan-nusantara")
        self.assertEqual(len(repo.list_versions(rebuilt["id"])), 1)

    def test_seed_baked_products_never_removes_an_analyst_product(self) -> None:
        repo = FakeRepo(CONTENT)
        analyst = repo.create_product(
            slug="produk-analis",
            product="Produk Analis",
            code="BNS-ANS-001",
            category="tabungan",
        )

        self.assertEqual(seed_baked_products(repo, CONTENT, StubEmbedder()), [])
        self.assertIsNotNone(repo.get_product_by_id(analyst["id"]))

    def test_seed_does_not_restore_a_deleted_product(self) -> None:
        repo = FakeRepo(CONTENT)
        product = repo.get_product("tabungan-nusantara")
        repo.remove_product(product["id"])

        self.assertEqual(seed_baked_products(repo, CONTENT, StubEmbedder()), [])
        self.assertIsNone(repo.get_product("tabungan-nusantara"))
        self.assertIn("tabungan-nusantara", repo.deleted_slugs())


if __name__ == "__main__":
    unittest.main()
