from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.prompt import build_system_prompt  # noqa: E402
from app.retrieval import (  # noqa: E402
    Retriever,
    find_mentioned_slugs,
    preferred_sections,
)
from app.seed import seed_products  # noqa: E402
from fakes import FakeRepo  # noqa: E402

CONTENT = REPO_ROOT / "content"

PRODUCT_NAMES = sorted(
    [
        ("Tabungan Nusantara", "tabungan-nusantara"),
        ("Tabungan Nusantara Prima", "tabungan-nusantara-prima"),
        ("Tabungan Nusantara Klasik", "tabungan-nusantara-klasik"),
        ("Tabungan Payroll Nusantara", "tabungan-payroll-nusantara"),
        ("Deposito Berjangka Nusantara 12 Bulan", "deposito-nusantara-12-bulan"),
    ],
    key=lambda item: len(item[0]),
    reverse=True,
)


class MentionDetectionTest(unittest.TestCase):
    def test_longest_name_does_not_also_match_prefix(self) -> None:
        self.assertEqual(
            find_mentioned_slugs("biaya Tabungan Nusantara Prima", PRODUCT_NAMES),
            ["tabungan-nusantara-prima"],
        )

    def test_two_non_overlapping_mentions_both_match(self) -> None:
        found = find_mentioned_slugs(
            "apa bedanya Tabungan Nusantara dan Tabungan Nusantara Prima",
            PRODUCT_NAMES,
        )
        self.assertEqual(
            set(found), {"tabungan-nusantara", "tabungan-nusantara-prima"}
        )

    def test_classic_product_matches(self) -> None:
        self.assertEqual(
            find_mentioned_slugs("apakah tabungan nusantara klasik masih dibuka", PRODUCT_NAMES),
            ["tabungan-nusantara-klasik"],
        )

    def test_partial_name_does_not_match(self) -> None:
        self.assertEqual(find_mentioned_slugs("bunga deposito 12 bulan", PRODUCT_NAMES), [])

    def test_unrelated_query_matches_nothing(self) -> None:
        self.assertEqual(find_mentioned_slugs("berapa saldo saya", PRODUCT_NAMES), [])


class SectionPreferenceTest(unittest.TestCase):
    def test_difference_defaults_to_features_and_fees(self) -> None:
        self.assertEqual(preferred_sections("apa bedanya X dan Y"), ("Fitur", "Biaya"))

    def test_tabungan_does_not_trigger_bunga(self) -> None:
        self.assertEqual(
            preferred_sections("apa bedanya Tabungan Nusantara dan Tabungan Nusantara Prima"),
            ("Fitur", "Biaya"),
        )

    def test_fee_keywords_win(self) -> None:
        self.assertEqual(preferred_sections("berapa biaya administrasi"), ("Biaya",))

    def test_requirement_keywords_win(self) -> None:
        self.assertEqual(
            preferred_sections("syarat dan dokumen pengajuan"), ("Syarat & Ketentuan",)
        )

    def test_installment_keywords_pick_simulation(self) -> None:
        self.assertEqual(preferred_sections("simulasi angsuran per bulan"), ("Simulasi",))


class StubEmbedder:
    """Two axes: fee text vs everything else, so dense ranking is predictable."""

    def _vector(self, text: str) -> list[float]:
        lowered = text.lower()
        if "biaya" in lowered:
            return [1.0, 0.0]
        if "zzz" in lowered:
            return [0.707, 0.707]
        return [0.0, 1.0]

    def encode_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def encode_query(self, text: str) -> list[float]:
        return self._vector(text)


class RetrieverTest(unittest.TestCase):
    def setUp(self) -> None:
        self.embedder = StubEmbedder()
        repo = FakeRepo(CONTENT, seed=False)
        seed_products(repo, CONTENT, self.embedder)
        self.retriever = Retriever(load_settings(), repo, self.embedder)

    def test_dense_and_bm25_both_contribute(self) -> None:
        dense = self.retriever.search("biaya")
        self.assertTrue(dense.gate_passed)
        self.assertEqual(dense.chunks[0].metadata["section"], "Biaya")
        self.assertAlmostEqual(dense.chunks[0].dense_similarity, 1.0)

        lexical = self.retriever.search("administrasi")
        self.assertTrue(
            any(
                chunk.metadata["section"] == "Biaya" and chunk.bm25_score > 0
                for chunk in lexical.chunks
            )
        )

    def test_asking_about_a_discontinued_product_reaches_the_prompt(self) -> None:
        result = self.retriever.search(
            "Apakah Tabungan Nusantara Klasik masih tersedia?"
        )
        self.assertTrue(
            any(
                chunk.metadata["slug"] == "tabungan-nusantara-klasik"
                for chunk in result.chunks
            ),
            result.ids,
        )
        sources = [
            {"id": chunk.id, "text": chunk.text, "metadata": chunk.metadata}
            for chunk in result.chunks
        ]
        prompt = build_system_prompt(sources)
        self.assertIn("(status: discontinued)", prompt)

    def test_filters_restrict_both_legs(self) -> None:
        result = self.retriever.search("biaya", filters={"category": "deposito"})
        self.assertTrue(result.chunks)
        self.assertTrue(
            all(chunk.metadata["category"] == "deposito" for chunk in result.chunks)
        )

    def test_gate_fails_when_nothing_is_close(self) -> None:
        result = self.retriever.search("zzz")
        self.assertFalse(result.gate_passed)
        self.assertLess(
            result.best_dense_similarity, self.retriever.settings.min_dense_similarity
        )

    def test_unknown_filter_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.retriever.search("biaya", filters={"bogus": "x"})

    def test_a_failed_rebuild_keeps_the_previous_cache(self) -> None:
        before = self.retriever.chunk_count
        with patch("rank_bm25.BM25Okapi", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.retriever.reload()
        self.assertEqual(self.retriever.chunk_count, before)


if __name__ == "__main__":
    unittest.main()
