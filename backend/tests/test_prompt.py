from __future__ import annotations

import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.prompt import (  # noqa: E402
    GAP_PREFIX,
    REFUSE_DECLINED,
    REFUSE_UNSUPPORTED,
    build_system_prompt,
    parse_answer,
)


class ParseAnswerTest(unittest.TestCase):
    def test_extracts_citations(self) -> None:
        parsed = parse_answer("Biaya bulanan Rp 5.000 [1]. Bebas jika [2].")
        self.assertEqual(parsed.citations, [1, 2])

    def test_gap_opener_detected(self) -> None:
        parsed = parse_answer(f"{GAP_PREFIX} informasi denda belum tersedia. [1]")
        self.assertTrue(parsed.has_gap)

    def test_refusal_opener_detected(self) -> None:
        parsed = parse_answer(f"{REFUSE_DECLINED} Silakan hubungi call center.")
        self.assertTrue(parsed.is_refusal)

    def test_unsupported_opener_detected(self) -> None:
        parsed = parse_answer(f"{REFUSE_UNSUPPORTED} Hubungi kami.")
        self.assertTrue(parsed.is_unsupported)

    def test_normal_answer_is_not_a_refusal(self) -> None:
        parsed = parse_answer("Biaya administrasi Rp 5.000 [1].")
        self.assertFalse(parsed.is_refusal)
        self.assertFalse(parsed.is_unsupported)
        self.assertFalse(parsed.has_gap)

    def test_no_citations(self) -> None:
        self.assertEqual(parse_answer("Halo.").citations, [])


class BuildPromptTest(unittest.TestCase):
    def _source(self, **overrides) -> dict:
        metadata = {
            "product": "Tabungan Nusantara",
            "section": "Biaya",
            "source_file": "products/tabungan-nusantara.md",
            "effective_date": "2026-01-01",
        }
        metadata.update(overrides.get("metadata", {}))
        return {
            "id": overrides.get("id", "tabungan-nusantara::biaya"),
            "text": overrides.get("text", "Biaya administrasi Rp 5.000."),
            "metadata": metadata,
        }

    def test_sources_numbered_from_one(self) -> None:
        prompt = build_system_prompt([self._source(), self._source(id="x")])
        self.assertIn("[1] Tabungan Nusantara — Biaya", prompt)
        self.assertIn("[2] Tabungan Nusantara — Biaya", prompt)
        self.assertIn("Rp 5.000", prompt)

    def test_source_header_carries_the_product_status(self) -> None:
        for status in ("active", "discontinued"):
            prompt = build_system_prompt(
                [self._source(metadata={"status": status})]
            )
            self.assertIn(
                f"[1] Tabungan Nusantara — Biaya (status: {status})", prompt
            )

    def test_declined_prompt_is_single_sentence_instruction(self) -> None:
        prompt = build_system_prompt([], declined=True)
        self.assertIn(REFUSE_DECLINED, prompt)
        self.assertIn("tepat satu kalimat", prompt)

    def test_unsupported_prompt(self) -> None:
        prompt = build_system_prompt([], unsupported=True)
        self.assertIn(REFUSE_UNSUPPORTED, prompt)

    def test_preamble_requires_citations(self) -> None:
        prompt = build_system_prompt([self._source()])
        self.assertIn("[1]", prompt)
        self.assertIn("WAJIB diakhiri sitasi inline", prompt)


if __name__ == "__main__":
    unittest.main()
