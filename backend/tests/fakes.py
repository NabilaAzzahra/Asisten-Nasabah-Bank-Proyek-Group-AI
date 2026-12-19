"""In-memory `Repository` for tests, seeded from `content/`."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.repo import Conflict, NotFound, PUBLISHABLE_STATUSES, PublishRejected
from app.seed import seed_products


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(
        sum(b * b for b in right)
    )
    return dot / norm if norm else 0.0


class FakeRepo:
    def __init__(self, content_dir: Path, *, seed: bool = True) -> None:
        self._products: dict[str, dict[str, Any]] = {}
        self._versions: dict[str, dict[str, Any]] = {}
        self._chunks: dict[str, dict[str, Any]] = {}
        self._cases: dict[str, dict[str, Any]] = {}
        self._holdings: dict[tuple[str, str], dict[str, Any]] = {}
        self._documents: dict[str, dict[str, Any]] = {}
        self._publications: list[dict[str, Any]] = []
        self._deleted_slugs: set[str] = set()

        if seed:
            seed_products(self, content_dir)

    def list_products(self) -> list[dict[str, Any]]:
        return [dict(row) for row in sorted(
            self._products.values(), key=lambda row: row["slug"]
        )]

    def list_published_products(self) -> list[dict[str, Any]]:
        published = {
            row["product_id"]
            for row in self._versions.values()
            if row["status"] == "published"
        }
        return [
            dict(row)
            for row in sorted(
                self._products.values(), key=lambda row: row["slug"]
            )
            if row["id"] in published
        ]

    def get_product(self, slug: str) -> dict[str, Any] | None:
        for row in self._products.values():
            if row["slug"] == slug:
                return dict(row)
        return None

    def get_product_by_id(self, product_id: str) -> dict[str, Any] | None:
        row = self._products.get(product_id)
        return dict(row) if row else None

    def create_product(
        self,
        *,
        slug: str,
        product: str,
        code: str,
        category: str,
        status: str = "active",
    ) -> dict[str, Any]:
        if any(row["slug"] == slug for row in self._products.values()):
            raise Conflict(f"duplicate product slug {slug!r}")
        if slug in self._deleted_slugs:
            raise Conflict(f"deleted product slug {slug!r}")
        if any(
            row["code"].lower() == code.lower()
            for row in self._products.values()
        ):
            raise Conflict(f"duplicate product code {code!r}")
        row = {
            "id": str(uuid.uuid4()),
            "slug": slug,
            "product": product,
            "code": code,
            "category": category,
            "status": status,
            "created_at": _now(),
        }
        self._products[row["id"]] = row
        return dict(row)

    def update_product(
        self,
        product_id: str,
        *,
        product: str,
        code: str,
        category: str,
        status: str,
    ) -> dict[str, Any]:
        row = self._products.get(product_id)
        if row is None:
            raise NotFound(f"products/{product_id}")
        if any(
            other_id != product_id
            and other["code"].lower() == code.lower()
            for other_id, other in self._products.items()
        ):
            raise Conflict(f"duplicate product code {code!r}")
        row.update(
            product=product, code=code, category=category, status=status
        )
        version_ids = {
            version_id
            for version_id, version in self._versions.items()
            if version["product_id"] == product_id
            and version["status"] == "published"
        }
        # shortcut: embedding_text/bm25_text keep the old name until republish.
        for chunk in self._chunks.values():
            if chunk["product_version_id"] in version_ids:
                chunk["metadata"] = {
                    **chunk["metadata"],
                    "slug": row["slug"],
                    "product": product,
                    "code": code,
                    "category": category,
                    "status": status,
                }
        return dict(row)

    def delete_product(self, product_id: str) -> None:
        version_ids = {
            version_id
            for version_id, version in self._versions.items()
            if version["product_id"] == product_id
        }
        self._chunks = {
            chunk_id: chunk
            for chunk_id, chunk in self._chunks.items()
            if chunk["product_version_id"] not in version_ids
        }
        self._versions = {
            version_id: version
            for version_id, version in self._versions.items()
            if version["product_id"] != product_id
        }
        self._cases = {
            case_id: case
            for case_id, case in self._cases.items()
            if case["product_id"] != product_id
        }
        self._publications = [
            row for row in self._publications if row["product_id"] != product_id
        ]
        self._products.pop(product_id, None)

    def remove_product(self, product_id: str) -> None:
        row = self._products.get(product_id)
        if row is None:
            raise NotFound(f"products/{product_id}")
        self._deleted_slugs.add(row["slug"])
        self.delete_product(product_id)

    def deleted_slugs(self) -> set[str]:
        return set(self._deleted_slugs)

    def list_versions(self, product_id: str) -> list[dict[str, Any]]:
        rows = [
            row for row in self._versions.values() if row["product_id"] == product_id
        ]
        return [dict(row) for row in sorted(
            rows, key=lambda row: row["version"], reverse=True
        )]

    def get_version(self, version_id: str) -> dict[str, Any] | None:
        row = self._versions.get(version_id)
        return dict(row) if row else None

    def create_version(
        self,
        *,
        product_id: str,
        version: int,
        markdown: str,
        status: str = "draft",
        contract_errors: list[Any] | None = None,
        source_document_id: str | None = None,
        created_by: str | None = None,
    ) -> dict[str, Any]:
        if any(
            row["product_id"] == product_id and row["version"] == version
            for row in self._versions.values()
        ):
            raise Conflict(f"product_versions/{product_id}/{version}")
        if status == "published" and any(
            row["product_id"] == product_id and row["status"] == "published"
            for row in self._versions.values()
        ):
            raise ValueError(f"product {product_id!r} already has a published version")
        now = _now()
        row = {
            "id": str(uuid.uuid4()),
            "product_id": product_id,
            "version": version,
            "markdown": markdown,
            "status": status,
            "source_document_id": source_document_id,
            "contract_errors": list(contract_errors or []),
            "created_by": created_by,
            "created_at": now,
            "published_at": now if status == "published" else None,
        }
        self._versions[row["id"]] = row
        return dict(row)

    def update_version(
        self, version_id: str, fields: dict[str, Any]
    ) -> dict[str, Any]:
        row = self._versions.get(version_id)
        if row is None:
            raise NotFound(f"product_versions/{version_id}")
        if fields.get("status") == "published" and any(
            other["product_id"] == row["product_id"]
            and other["status"] == "published"
            and other["id"] != version_id
            for other in self._versions.values()
        ):
            raise ValueError(
                f"product {row['product_id']!r} already has a published version"
            )
        row.update(fields)
        if fields.get("status") == "published":
            row["published_at"] = _now()
        return dict(row)

    def publish_version(
        self,
        version_id: str,
        chunks: list[dict[str, Any]],
        published_by: str | None = None,
    ) -> dict[str, Any]:
        row = self._versions.get(version_id)
        if row is None:
            raise NotFound(f"product_versions/{version_id}")
        if row["status"] not in PUBLISHABLE_STATUSES:
            raise PublishRejected(
                f"version {version_id} is {row['status']} and cannot be published"
            )

        product_id = row["product_id"]
        for other_id, other in self._versions.items():
            if other["product_id"] == product_id and other["status"] == "published":
                other["status"] = "archived"

        product = self._products[product_id]
        version_ids = {
            other_id
            for other_id, other in self._versions.items()
            if other["product_id"] == product_id
        }
        self._chunks = {
            chunk_id: chunk
            for chunk_id, chunk in self._chunks.items()
            if chunk["product_version_id"] not in version_ids
        }
        for chunk in chunks:
            # The Product row wins over the draft front matter.
            metadata = {
                **chunk["metadata"],
                "slug": product["slug"],
                "product": product["product"],
                "code": product["code"],
                "category": product["category"],
                "status": product["status"],
            }
            self._chunks[chunk["id"]] = {
                **chunk,
                "metadata": metadata,
                "product_version_id": version_id,
            }

        row["status"] = "published"
        row["published_at"] = _now()
        self._publications.append(
            {
                "id": str(uuid.uuid4()),
                "product_id": product_id,
                "version_id": version_id,
                "published_by": published_by,
                "published_at": row["published_at"],
            }
        )
        return dict(row)

    def list_publications(self, product_id: str) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self._publications
            if row["product_id"] == product_id
        ]

    def published_product_count(self) -> int:
        return len(
            {
                row["product_id"]
                for row in self._versions.values()
                if row["status"] == "published"
            }
        )

    def get_source_document(self, document_id: str) -> dict[str, Any] | None:
        for row in self._documents.values():
            if row["id"] == document_id:
                return dict(row)
        return None

    def find_source_document(self, sha256: str) -> dict[str, Any] | None:
        row = self._documents.get(sha256)
        return dict(row) if row else None

    def create_source_document(
        self,
        *,
        filename: str,
        sha256: str,
        page_count: int,
        storage_path: str,
        uploaded_by: str | None = None,
    ) -> dict[str, Any]:
        if sha256 in self._documents:
            raise Conflict(f"duplicate source document sha256 {sha256!r}")
        row = {
            "id": str(uuid.uuid4()),
            "filename": filename,
            "sha256": sha256,
            "page_count": page_count,
            "storage_path": storage_path,
            "uploaded_by": uploaded_by,
            "uploaded_at": _now(),
        }
        self._documents[sha256] = row
        return dict(row)

    def list_chunks(
        self, product_version_id: str | None = None
    ) -> list[dict[str, Any]]:
        rows = [
            row
            for row in self._chunks.values()
            if product_version_id is None
            or row["product_version_id"] == product_version_id
        ]
        return [dict(row) for row in sorted(rows, key=lambda row: row["id"])]

    def replace_chunks(
        self, product_version_id: str, chunks: list[dict[str, Any]]
    ) -> None:
        self._chunks = {
            chunk_id: row
            for chunk_id, row in self._chunks.items()
            if row["product_version_id"] != product_version_id
        }
        for chunk in chunks:
            row = {**chunk, "product_version_id": product_version_id}
            self._chunks[row["id"]] = row

    def match_chunks(
        self,
        query_embedding: list[float],
        *,
        k: int = 8,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        filters = filters or {}
        rows = [
            row
            for row in self.list_chunks()
            if all(
                row["metadata"].get(key) == value
                for key, value in filters.items()
            )
        ]
        scored = [
            {
                "id": row["id"],
                "text": row["text"],
                "metadata": row["metadata"],
                "similarity": _cosine(query_embedding, row["embedding"])
                if row["embedding"]
                else 0.0,
            }
            for row in rows
        ]
        scored.sort(key=lambda row: (-row["similarity"], row["id"]))
        return scored[:k]

    def list_eval_cases(self, product_id: str) -> list[dict[str, Any]]:
        rows = [
            row for row in self._cases.values() if row["product_id"] == product_id
        ]
        return [dict(row) for row in sorted(
            rows, key=lambda row: row["created_at"]
        )]

    def add_eval_case(
        self,
        *,
        product_id: str,
        question: str,
        expected_slug: str,
        expected_section: str,
    ) -> dict[str, Any]:
        row = {
            "id": str(uuid.uuid4()),
            "product_id": product_id,
            "question": question,
            "expected_slug": expected_slug,
            "expected_section": expected_section,
            "created_at": _now(),
        }
        self._cases[row["id"]] = row
        return dict(row)

    def remove_eval_case(self, case_id: str) -> None:
        self._cases.pop(case_id, None)

    def list_holdings(self, user_id: str) -> list[dict[str, Any]]:
        rows = [
            row for row in self._holdings.values() if row["user_id"] == user_id
        ]
        return [dict(row) for row in sorted(
            rows, key=lambda row: (row["opened_at"], row["slug"])
        )]

    def add_holding(
        self,
        *,
        user_id: str,
        slug: str,
        account_no: str,
        opened_at: str,
        status: str = "active",
    ) -> dict[str, Any]:
        row = {
            "user_id": user_id,
            "slug": slug,
            "account_no": account_no,
            "status": status,
            "opened_at": opened_at,
        }
        self._holdings[(user_id, slug)] = row
        return dict(row)
