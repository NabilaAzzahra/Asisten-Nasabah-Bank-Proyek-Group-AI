"""Seed the baked products into a repository: products, versions, chunks, eval cases."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from .catalog import Product, load_catalog
from .chunking import Chunk, load_chunks
from .eval_cases import availability_case, eval_case
from .repo import Repository


class PassageEmbedder(Protocol):
    def encode_passages(self, texts: list[str]) -> list[list[float]]: ...


def _insert_product(
    repo: Repository,
    content_dir: Path,
    product: Product,
    chunks: list[Chunk],
    embedder: PassageEmbedder | None,
    row: dict[str, Any] | None = None,
) -> None:
    """Insert a served Product; keep an existing row's identity and status.

    `row` is the Product being repaired. The products row is authoritative over
    `content/catalog.yaml` (Q17), so a repair uses its name, code, category, and
    status instead of resetting an Analyst edit.
    """
    identity = row or {
        "product": product.product,
        "code": product.code,
        "category": product.category,
        "status": product.status,
    }
    markdown = (content_dir / "products" / f"{product.slug}.md").read_text(
        encoding="utf-8"
    )
    embeddings = (
        embedder.encode_passages([chunk.embedding_text for chunk in chunks])
        if embedder is not None
        else [None] * len(chunks)
    )

    created = repo.create_product(
        slug=product.slug,
        product=identity["product"],
        code=identity["code"],
        category=identity["category"],
        status=identity["status"],
    )
    version = repo.create_version(
        product_id=created["id"],
        version=1,
        markdown=markdown,
        status="published",
    )
    repo.replace_chunks(
        version["id"],
        [
            {
                "id": chunk.id,
                "slug": chunk.slug,
                "section": chunk.section,
                "text": chunk.text,
                "embedding_text": chunk.embedding_text,
                "bm25_text": chunk.bm25_text,
                "metadata": {
                    **chunk.metadata,
                    "slug": chunk.slug,
                    "product": identity["product"],
                    "code": identity["code"],
                    "category": identity["category"],
                    "status": identity["status"],
                },
                "embedding": embedding,
            }
            for chunk, embedding in zip(chunks, embeddings)
        ],
    )
    for chunk in chunks:
        repo.add_eval_case(
            product_id=created["id"],
            **eval_case(chunk.section, identity["product"], product.slug),
        )
    if identity["status"] == "discontinued":
        repo.add_eval_case(
            product_id=created["id"],
            **availability_case(identity["product"], product.slug),
        )


def _chunks_by_slug(content_dir: Path) -> dict[str, list[Chunk]]:
    chunks_by_slug: dict[str, list[Chunk]] = {}
    for chunk in load_chunks(content_dir):
        chunks_by_slug.setdefault(chunk.slug, []).append(chunk)
    return chunks_by_slug


def seed_products(
    repo: Repository, content_dir: Path, embedder: PassageEmbedder | None = None
) -> dict[str, int]:
    """Insert each catalog product once; skip any slug that already exists."""
    counts = {"products": 0, "versions": 0, "chunks": 0, "eval_cases": 0}
    chunks_by_slug = _chunks_by_slug(content_dir)
    deleted = repo.deleted_slugs()

    for product in load_catalog(content_dir).values():
        if product.slug in deleted or repo.get_product(product.slug) is not None:
            continue

        chunks = chunks_by_slug[product.slug]
        _insert_product(repo, content_dir, product, chunks, embedder)
        counts["products"] += 1
        counts["versions"] += 1
        counts["chunks"] += len(chunks)
        counts["eval_cases"] += len(chunks) + (
            1 if product.status == "discontinued" else 0
        )

    return counts


def _is_availability_case(case: dict[str, Any]) -> bool:
    # Loose on purpose: a rename keeps the old name in the question text.
    return "masih tersedia?" in case["question"]


def _is_seed_complete(
    repo: Repository,
    product: dict[str, Any],
    expected: list[Chunk],
) -> bool:
    served = [
        version
        for version in repo.list_versions(product["id"])
        if version["status"] == "published"
    ]
    if len(served) != 1:
        return False

    expected_sections = {chunk.section for chunk in expected}
    served_chunks = repo.list_chunks(served[0]["id"])
    if len(served_chunks) != len(expected):
        return False
    if {chunk["section"] for chunk in served_chunks} != expected_sections:
        return False

    cases = repo.list_eval_cases(product["id"])
    if any(case["expected_slug"] != product["slug"] for case in cases):
        return False
    covered = {
        case["expected_section"]
        for case in cases
        if case["expected_slug"] == product["slug"]
    }
    if not expected_sections <= covered:
        return False
    if product["status"] == "discontinued":
        return any(
            case["expected_slug"] == product["slug"]
            and _is_availability_case(case)
            for case in cases
        )
    return True


def seed_baked_products(
    repo: Repository, content_dir: Path, embedder: PassageEmbedder | None = None
) -> list[str]:
    """Seed missing baked Products and rebuild incomplete ones; return their slugs.

    Only slugs from the catalog are considered, so Analyst-created Products are
    never removed. A Product that already has one served version with exactly
    the expected Chunks and eval cases is left untouched.
    """
    chunks_by_slug = _chunks_by_slug(content_dir)
    seeded: list[str] = []
    deleted = repo.deleted_slugs()

    for product in load_catalog(content_dir).values():
        if product.slug in deleted:
            continue
        chunks = chunks_by_slug[product.slug]
        row = repo.get_product(product.slug)
        if row is not None:
            if _is_seed_complete(repo, row, chunks):
                continue
            # shortcut: delete-then-insert is not transactional; a crash mid
            # rebuild leaves the Product missing until the next startup.
            repo.delete_product(row["id"])
        _insert_product(repo, content_dir, product, chunks, embedder, row)
        seeded.append(product.slug)

    return seeded
