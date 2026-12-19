"""Corpus loading: front matter, section splitting, chunk construction.

A chunk is one H2 section of one product file. Tables are never split because
splitting only happens on H2 boundaries.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

REQUIRED_SECTIONS = (
    "Fitur",
    "Syarat & Ketentuan",
    "Biaya",
    "Simulasi",
    "Cara Pengajuan",
)

REQUIRED_FRONT_MATTER = (
    "product",
    "slug",
    "code",
    "category",
    "status",
    "effective_date",
    "currency",
    "audience",
    "disclaimer",
)

VALID_STATUS = ("active", "discontinued")




class CorpusError(ValueError):
    """Raised when a product file violates the content contract."""


@dataclass(frozen=True)
class Chunk:
    id: str
    slug: str
    product: str
    section: str
    text: str
    embedding_text: str
    bm25_text: str
    metadata: dict[str, str]


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        raise CorpusError("file must start with a '---' front matter block")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise CorpusError("unterminated front matter block")

    raw = text[4:end]
    body = text[end + 5 :]

    fields: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            raise CorpusError(f"malformed front matter line: {line!r}")
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip().strip('"').strip("'")

    return fields, body


def split_sections(body: str) -> list[tuple[str, str]]:
    """Split on H2 headings, ignoring headings inside fenced code blocks."""
    sections: list[tuple[str, str]] = []
    current_name: str | None = None
    current_lines: list[str] = []
    in_fence = False
    fence_marker = ""

    for line in body.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence, fence_marker = True, marker
            elif marker == fence_marker:
                in_fence, fence_marker = False, ""
            if current_name is not None:
                current_lines.append(line)
            continue

        if not in_fence and line.startswith("## "):
            if current_name is not None:
                sections.append((current_name, "\n".join(current_lines).strip()))
            current_name = line[3:].strip()
            current_lines = []
            continue

        if current_name is not None:
            current_lines.append(line)

    if current_name is not None:
        sections.append((current_name, "\n".join(current_lines).strip()))
    return sections


def _section_slug(section: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", section.lower()).strip("-")


def chunk_markdown(text: str, slug: str, filename_hint: str) -> list[Chunk]:
    """Chunk a markdown string; `filename_hint` labels errors and provenance."""
    fields, body = parse_front_matter(text)

    missing = [key for key in REQUIRED_FRONT_MATTER if not fields.get(key)]
    if missing:
        raise CorpusError(f"{filename_hint}: missing front matter keys {missing}")

    if fields["slug"] != slug:
        raise CorpusError(
            f"{filename_hint}: filename must equal slug {fields['slug']!r}"
        )

    status = fields["status"]
    if status not in VALID_STATUS:
        raise CorpusError(f"{filename_hint}: status must be one of {VALID_STATUS}")

    sections = split_sections(body)
    if not sections:
        raise CorpusError(f"{filename_hint}: no '## ' sections found")

    names = [name for name, _ in sections]
    missing_sections = [name for name in REQUIRED_SECTIONS if name not in names]
    if missing_sections:
        raise CorpusError(f"{filename_hint}: missing sections {missing_sections}")
    unexpected = [name for name in names if name not in REQUIRED_SECTIONS]
    if unexpected:
        raise CorpusError(f"{filename_hint}: unexpected sections {unexpected}")
    if len(names) != len(set(names)):
        raise CorpusError(f"{filename_hint}: duplicate section headings")

    chunks: list[Chunk] = []
    for name, content in sections:
        if not content.strip():
            raise CorpusError(f"{filename_hint}: section {name!r} is empty")

        embedding_text = f"{fields['product']} — {name}\n\n{content}"
        bm25_text = f"{fields['product']} {name} {content}"
        chunks.append(
            Chunk(
                id=f"{slug}::{_section_slug(name)}",
                slug=slug,
                product=fields["product"],
                section=name,
                text=content,
                embedding_text=embedding_text,
                bm25_text=bm25_text,
                metadata={
                    "slug": slug,
                    "product": fields["product"],
                    "code": fields["code"],
                    "category": fields["category"],
                    "status": status,
                    "section": name,
                    "effective_date": fields["effective_date"],
                    "currency": fields["currency"],
                    "audience": fields["audience"],
                    "aliases": fields.get("aliases", ""),
                    "source_file": f"products/{filename_hint}",
                },
            )
        )
    return chunks


def chunk_document(path: Path) -> list[Chunk]:
    return chunk_markdown(path.read_text(encoding="utf-8"), path.stem, path.name)


def load_chunks(content_dir: Path) -> list[Chunk]:
    product_dir = content_dir / "products"
    if not product_dir.is_dir():
        raise CorpusError(f"product directory not found: {product_dir}")

    chunks: list[Chunk] = []
    seen: dict[str, Path] = {}
    for path in sorted(product_dir.glob("*.md")):
        doc_chunks = chunk_document(path)
        slug = doc_chunks[0].slug
        if slug in seen:
            raise CorpusError(f"duplicate slug {slug!r} in {seen[slug]} and {path}")
        seen[slug] = path
        chunks.extend(doc_chunks)

    if not chunks:
        raise CorpusError(f"no chunks found under {product_dir}")
    return chunks
