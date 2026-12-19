"""PDF ingestion: extract text/tables, draft five sections, validate the contract.

A draft is a normal product page (front matter + five H2 sections), so the same
chunker that validates the baked corpus validates drafts. On top of that, every
line that states a number must carry a page citation `[hal. N]`; a line without
one is a contract violation and keeps the version out of publish.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from .chunking import (
    CorpusError,
    chunk_markdown,
    parse_front_matter,
    split_sections,
)

CITATION = re.compile(r"\[hal\.\s*(\d+)\]")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")

DRAFT_SYSTEM = """Anda menyusun halaman produk bank dari teks PDF sumber.

Keluarkan TEPAT lima bagian, masing-masing diawali heading H2 dengan nama persis:
## Fitur
## Syarat & Ketentuan
## Biaya
## Simulasi
## Cara Pengajuan

Aturan:
- Gunakan HANYA fakta dari teks PDF. Jangan menambah fakta dari pengetahuan Anda.
- Setiap baris yang memuat angka WAJIB menyertakan sitasi halaman, formatnya [hal. N] dengan N nomor halaman sumber.
- Jangan menulis front matter, judul H1, atau bagian lain di luar lima bagian itu.
- Gunakan Bahasa Indonesia formal dan angka format Indonesia (Rp 1.000.000, 0,25%).
"""


@dataclass(frozen=True)
class Page:
    number: int
    text: str


@dataclass(frozen=True)
class ExtractedDocument:
    pages: list[Page]

    @property
    def page_count(self) -> int:
        return len(self.pages)

    def prompt(self) -> str:
        blocks: list[str] = []
        for page in self.pages:
            blocks.append(f"HALAMAN {page.number}\n{page.text}".strip())
        return "\n\n".join(blocks)


class DraftWriter(Protocol):
    def write(self, document: ExtractedDocument, product: str) -> str: ...


class LlmDraftWriter:
    def __init__(self, client: Any) -> None:
        self._client = client

    def write(self, document: ExtractedDocument, product: str) -> str:
        completion = self._client.complete(
            [
                {
                    "role": "user",
                    "content": f"Produk: {product}\n\n{document.prompt()}",
                }
            ],
            system=DRAFT_SYSTEM,
            temperature=0.1,
        )
        return completion.text


def extract_pdf(data: bytes) -> ExtractedDocument:
    """Extract per-page text and tables with pdfplumber."""
    import pdfplumber

    pages: list[Page] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            parts: list[str] = []
            text = page.extract_text() or ""
            if text.strip():
                parts.append(text.strip())
            for table in page.extract_tables() or []:
                rows = [
                    " | ".join("" if cell is None else str(cell) for cell in row)
                    for row in table
                    if row
                ]
                if rows:
                    parts.append("TABEL:\n" + "\n".join(rows))
            pages.append(Page(number=number, text="\n".join(parts).strip()))
    if not pages:
        raise ValueError("PDF tidak memiliki halaman.")
    return ExtractedDocument(pages=pages)


def _scalar(value: str) -> str:
    """Collapse whitespace and quotes so form text cannot break the front matter."""
    return " ".join(value.split()).replace('"', "'")


def assemble_markdown(metadata: dict[str, str], body: str) -> str:
    """Wrap the LLM's five sections in the front matter the chunker requires."""
    fields = {
        "product": metadata["product"],
        "slug": metadata["slug"],
        "code": metadata["code"],
        "category": metadata["category"],
        "status": metadata.get("status") or "active",
        "effective_date": metadata.get("effective_date") or date.today().isoformat(),
        "currency": metadata.get("currency") or "IDR",
        "audience": metadata.get("audience") or "individu",
        "disclaimer": metadata.get("disclaimer") or "fiktif",
    }
    front = "---\n" + "\n".join(
        f'{key}: "{_scalar(value)}"' for key, value in fields.items()
    ) + "\n---\n"
    return front + "\n" + body.strip() + "\n"


def citations(markdown: str) -> list[int]:
    """Page numbers cited in the draft, ascending."""
    return sorted({int(page) for page in CITATION.findall(markdown)})


def validate_draft(
    markdown: str, slug: str, page_count: int | None = None
) -> list[dict[str, Any]]:
    """Return every contract violation; an empty list means the draft is clean."""
    try:
        chunk_markdown(markdown, slug, "draft")
    except CorpusError as exc:
        # Structural errors are already the full story; citations need sections.
        return [{"code": "structure", "message": str(exc)}]

    _, body = parse_front_matter(markdown)
    errors: list[dict[str, Any]] = []
    for name, content in split_sections(body):
        pages = [int(page) for page in CITATION.findall(content)]
        if page_count is not None:
            invalid = sorted({page for page in pages if not 1 <= page <= page_count})
            if invalid:
                errors.append(
                    {
                        "code": "invalid_citation",
                        "section": name,
                        "pages": invalid,
                        "message": (
                            f"Bagian '{name}' menyitir halaman di luar PDF "
                            f"(1–{page_count}): {', '.join(map(str, invalid))}."
                        ),
                    }
                )

        uncited: list[str] = []
        for line in content.splitlines():
            if CITATION.search(line):
                # shortcut: one trailing citation covers every number on its
                # line; split it if a line ever mixes pages.
                continue
            uncited.extend(NUMBER.findall(line))
        if uncited:
            errors.append(
                {
                    "code": "uncited_number",
                    "section": name,
                    "numbers": uncited,
                    "message": (
                        f"Bagian '{name}' memuat angka tanpa sitasi halaman "
                        f"[hal. N]: {', '.join(uncited)}."
                    ),
                }
            )
    return errors


def preview_chunks(markdown: str, slug: str) -> list[dict[str, Any]]:
    """Chunks the draft would index; empty while the structure is invalid."""
    try:
        chunks = chunk_markdown(markdown, slug, "draft")
    except CorpusError:
        return []
    return [
        {"id": chunk.id, "section": chunk.section, "text": chunk.text}
        for chunk in chunks
    ]
