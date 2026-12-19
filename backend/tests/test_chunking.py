from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.chunking import (  # noqa: E402
    REQUIRED_SECTIONS,
    CorpusError,
    chunk_document,
    chunk_markdown,
    load_chunks,
    parse_front_matter,
    split_sections,
)

FRONT_MATTER = (
    "---\n"
    'product: "Rusak"\n'
    'slug: "rusak"\n'
    'code: "BNS-X-001"\n'
    'category: "tabungan"\n'
    'status: "active"\n'
    'effective_date: "2026-01-01"\n'
    'currency: "IDR"\n'
    'audience: "individu"\n'
    'disclaimer: "fiktif"\n'
    "---\n\n"
)


class ChunkingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.chunks = load_chunks(REPO_ROOT / "content")
        cls.by_id = {chunk.id: chunk for chunk in cls.chunks}

    def test_chunk_and_product_counts(self) -> None:
        self.assertEqual(len(self.chunks), 75)
        self.assertEqual(len({chunk.slug for chunk in self.chunks}), 15)

    def test_every_chunk_has_required_metadata(self) -> None:
        required = {
            "slug",
            "product",
            "code",
            "category",
            "status",
            "section",
            "effective_date",
            "currency",
            "audience",
            "source_file",
        }
        for chunk in self.chunks:
            self.assertTrue(required <= set(chunk.metadata), chunk.id)
            self.assertIn(chunk.section, REQUIRED_SECTIONS)

    def test_only_klasik_is_discontinued(self) -> None:
        discontinued = {
            chunk.slug for chunk in self.chunks if chunk.metadata["status"] == "discontinued"
        }
        self.assertEqual(discontinued, {"tabungan-nusantara-klasik"})

    def test_near_duplicate_pair_is_distinct(self) -> None:
        base = self.by_id["tabungan-nusantara::biaya"].text
        prima = self.by_id["tabungan-nusantara-prima::biaya"].text
        self.assertNotEqual(base, prima)
        self.assertIn("Rp 5.000", base)
        self.assertIn("Rp 0", prima)

    def test_fee_table_survives_in_one_chunk(self) -> None:
        biaya = self.by_id["deposito-nusantara-12-bulan::biaya"].text
        self.assertIn("| Jenis biaya | Besaran |", biaya)
        self.assertIn("Penalti pencairan sebelum jatuh tempo", biaya)
        self.assertIn("Biaya transfer dana ke bank lain saat jatuh tempo", biaya)

    def test_every_section_becomes_one_chunk(self) -> None:
        for slug in {chunk.slug for chunk in self.chunks}:
            sections = [
                chunk.section for chunk in self.chunks if chunk.slug == slug
            ]
            self.assertEqual(sorted(sections), sorted(REQUIRED_SECTIONS), slug)

    def test_section_heading_inside_code_fence_is_not_split(self) -> None:
        body = "intro\n\n## Fitur\n\na\n\n```\n## Not a heading\n```\n\n## Biaya\n\nb\n"
        sections = split_sections(body)
        self.assertEqual([name for name, _ in sections], ["Fitur", "Biaya"])

    def test_missing_section_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            content = Path(tmp) / "content"
            products = content / "products"
            products.mkdir(parents=True)
            (products / "rusak.md").write_text(
                "---\n"
                'product: "Rusak"\n'
                'slug: "rusak"\n'
                'code: "BNS-X-001"\n'
                'category: "tabungan"\n'
                'status: "active"\n'
                'effective_date: "2026-01-01"\n'
                'currency: "IDR"\n'
                'audience: "individu"\n'
                'disclaimer: "fiktif"\n'
                "---\n\n"
                "## Fitur\n\nisi\n",
                encoding="utf-8",
            )
            with self.assertRaises(CorpusError):
                load_chunks(content)

    def test_chunk_markdown_matches_the_file_version(self) -> None:
        path = REPO_ROOT / "content" / "products" / "tabungan-nusantara.md"
        from_file = chunk_document(path)
        from_text = chunk_markdown(
            path.read_text(encoding="utf-8"), path.stem, path.name
        )
        self.assertEqual(
            [chunk.id for chunk in from_text],
            [chunk.id for chunk in from_file],
        )
        self.assertEqual(
            [chunk.text for chunk in from_text],
            [chunk.text for chunk in from_file],
        )

    def test_chunk_markdown_reports_the_same_error_text_as_the_file(self) -> None:
        full = (
            "## Fitur\n\na\n## Syarat & Ketentuan\n\nb\n## Biaya\n\nc\n"
            "## Simulasi\n\nd\n## Cara Pengajuan\n\ne\n"
        )
        texts = [
            FRONT_MATTER,
            FRONT_MATTER + "## Fitur\n\nisi\n",
            FRONT_MATTER + full + "## Fitur\n\nf\n",
            FRONT_MATTER + full + "## Harga\n\nx\n",
            FRONT_MATTER.replace('code: "BNS-X-001"\n', "") + full,
            FRONT_MATTER.replace('status: "active"', 'status: "unknown"') + full,
            FRONT_MATTER + full.replace("## Fitur\n\na\n", "## Fitur\n\n"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for index, text in enumerate(texts):
                directory = Path(tmp) / str(index)
                directory.mkdir()
                path = directory / "rusak.md"
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(CorpusError) as from_file:
                    chunk_document(path)
                with self.assertRaises(CorpusError) as from_text:
                    chunk_markdown(text, "rusak", "rusak.md")
                self.assertEqual(str(from_text.exception), str(from_file.exception))

            mismatch = FRONT_MATTER + full
            path = Path(tmp) / "lain.md"
            path.write_text(mismatch, encoding="utf-8")
            with self.assertRaises(CorpusError) as from_file:
                chunk_document(path)
            with self.assertRaises(CorpusError) as from_text:
                chunk_markdown(mismatch, "lain", "lain.md")
            self.assertEqual(str(from_text.exception), str(from_file.exception))

    def test_front_matter_requires_terminator(self) -> None:
        with self.assertRaises(CorpusError):
            parse_front_matter('---\nproduct: "X"\n')


if __name__ == "__main__":
    unittest.main()
