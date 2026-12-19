"""Data access boundary: business code talks to a `Repository`, not a client.

Two implementations: `SupabaseRepo` (real, service_role only) and
`tests/fakes.FakeRepo` (in memory, seeded from `content/`). Tests import the
protocol and the fake, so no Supabase credentials or network are needed.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Protocol


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# A version in one of these states may become the served version. Shared so the
# API and the fake reject the same statuses.
PUBLISHABLE_STATUSES = ("draft", "archived")


def _pg_code(exc: Exception) -> str | None:
    return getattr(exc, "code", None)


class NotFound(LookupError):
    """A repository row the caller asked to mutate does not exist."""


class Conflict(ValueError):
    """A unique constraint rejected an insert that raced another writer."""


class PublishRejected(Exception):
    """The Publication RPC rejected the version, e.g. it is already published."""


def _conflict_on_duplicate(exc: Exception, detail: str) -> None:
    """Map a Postgres unique violation to Conflict; re-raise anything else."""
    if _pg_code(exc) == "23505":
        raise Conflict(detail) from exc
    raise


class Repository(Protocol):
    # products
    def list_products(self) -> list[dict[str, Any]]: ...

    def list_published_products(self) -> list[dict[str, Any]]: ...

    def get_product(self, slug: str) -> dict[str, Any] | None: ...

    def get_product_by_id(self, product_id: str) -> dict[str, Any] | None: ...

    def create_product(
        self,
        *,
        slug: str,
        product: str,
        code: str,
        category: str,
        status: str = "active",
    ) -> dict[str, Any]: ...

    def update_product(
        self,
        product_id: str,
        *,
        product: str,
        code: str,
        category: str,
        status: str,
    ) -> dict[str, Any]: ...

    def delete_product(self, product_id: str) -> None: ...

    # The user-facing delete: tombstones the slug so seeding cannot restore it.
    def remove_product(self, product_id: str) -> None: ...

    def deleted_slugs(self) -> set[str]: ...

    # product_versions
    def list_versions(self, product_id: str) -> list[dict[str, Any]]: ...

    def get_version(self, version_id: str) -> dict[str, Any] | None: ...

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
    ) -> dict[str, Any]: ...

    def update_version(
        self, version_id: str, fields: dict[str, Any]
    ) -> dict[str, Any]: ...

    def publish_version(
        self,
        version_id: str,
        chunks: list[dict[str, Any]],
        published_by: str | None = None,
    ) -> dict[str, Any]: ...

    def list_publications(self, product_id: str) -> list[dict[str, Any]]: ...

    def published_product_count(self) -> int: ...

    # source_documents
    def get_source_document(self, document_id: str) -> dict[str, Any] | None: ...

    def find_source_document(self, sha256: str) -> dict[str, Any] | None: ...

    def create_source_document(
        self,
        *,
        filename: str,
        sha256: str,
        page_count: int,
        storage_path: str,
        uploaded_by: str | None = None,
    ) -> dict[str, Any]: ...

    # chunks
    def list_chunks(
        self, product_version_id: str | None = None
    ) -> list[dict[str, Any]]: ...

    def replace_chunks(
        self, product_version_id: str, chunks: list[dict[str, Any]]
    ) -> None: ...

    def match_chunks(
        self,
        query_embedding: list[float],
        *,
        k: int = 8,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]: ...

    # eval_cases
    def list_eval_cases(self, product_id: str) -> list[dict[str, Any]]: ...

    def add_eval_case(
        self,
        *,
        product_id: str,
        question: str,
        expected_slug: str,
        expected_section: str,
    ) -> dict[str, Any]: ...

    # user_products
    def list_holdings(self, user_id: str) -> list[dict[str, Any]]: ...

    def add_holding(
        self,
        *,
        user_id: str,
        slug: str,
        account_no: str,
        opened_at: str,
        status: str = "active",
    ) -> dict[str, Any]: ...


class SupabaseRepo:
    """PostgREST + pgvector through the Supabase client, service_role only."""

    def __init__(self, url: str, service_key: str) -> None:
        from supabase import create_client

        self._client = create_client(url, service_key)

    def _rows(self, query) -> list[dict[str, Any]]:
        return query.execute().data or []

    def _one(self, query) -> dict[str, Any] | None:
        rows = self._rows(query)
        return rows[0] if rows else None

    def list_products(self) -> list[dict[str, Any]]:
        return self._rows(
            self._client.table("products").select("*").order("slug")
        )

    def list_published_products(self) -> list[dict[str, Any]]:
        published = self._rows(
            self._client.table("product_versions")
            .select("product_id")
            .eq("status", "published")
        )
        ids = [row["product_id"] for row in published]
        if not ids:
            return []
        return self._rows(
            self._client.table("products")
            .select("*")
            .in_("id", ids)
            .order("slug")
        )

    def get_product(self, slug: str) -> dict[str, Any] | None:
        return self._one(
            self._client.table("products").select("*").eq("slug", slug).limit(1)
        )

    def get_product_by_id(self, product_id: str) -> dict[str, Any] | None:
        return self._one(
            self._client.table("products").select("*").eq("id", product_id).limit(1)
        )

    def create_product(
        self,
        *,
        slug: str,
        product: str,
        code: str,
        category: str,
        status: str = "active",
    ) -> dict[str, Any]:
        row = {
            "slug": slug,
            "product": product,
            "code": code,
            "category": category,
            "status": status,
        }
        try:
            return self._client.table("products").insert(row).execute().data[0]
        except Exception as exc:
            _conflict_on_duplicate(exc, f"products/{slug}")

    def update_product(
        self,
        product_id: str,
        *,
        product: str,
        code: str,
        category: str,
        status: str,
    ) -> dict[str, Any]:
        try:
            data = (
                self._client.rpc(
                    "update_product",
                    {
                        "p_product_id": product_id,
                        "p_product": product,
                        "p_code": code,
                        "p_category": category,
                        "p_status": status,
                    },
                )
                .execute()
                .data
            )
        except Exception as exc:
            if _pg_code(exc) == "P0002":
                raise NotFound(f"products/{product_id}") from exc
            if _pg_code(exc) == "23505":
                raise Conflict(f"products/{product_id}") from exc
            raise
        row = data[0] if isinstance(data, list) else data
        if not row:
            raise NotFound(f"products/{product_id}")
        return row

    def delete_product(self, product_id: str) -> None:
        # Versions, chunks, eval cases, and publications cascade from products.
        self._client.table("products").delete().eq("id", product_id).execute()

    def remove_product(self, product_id: str) -> None:
        try:
            self._client.rpc(
                "delete_product", {"p_product_id": product_id}
            ).execute()
        except Exception as exc:
            if _pg_code(exc) == "P0002":
                raise NotFound(f"products/{product_id}") from exc
            raise

    def deleted_slugs(self) -> set[str]:
        return {
            row["slug"]
            for row in self._rows(
                self._client.table("deleted_products").select("slug")
            )
        }

    def list_versions(self, product_id: str) -> list[dict[str, Any]]:
        return self._rows(
            self._client.table("product_versions")
            .select("*")
            .eq("product_id", product_id)
            .order("version", desc=True)
        )

    def get_version(self, version_id: str) -> dict[str, Any] | None:
        return self._one(
            self._client.table("product_versions")
            .select("*")
            .eq("id", version_id)
            .limit(1)
        )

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
        row = {
            "product_id": product_id,
            "version": version,
            "markdown": markdown,
            "status": status,
            "contract_errors": contract_errors or [],
            "source_document_id": source_document_id,
            "created_by": created_by,
            "published_at": _now() if status == "published" else None,
        }
        try:
            return (
                self._client.table("product_versions")
                .insert(row)
                .execute()
                .data[0]
            )
        except Exception as exc:
            _conflict_on_duplicate(
                exc, f"product_versions/{product_id}/{version}"
            )

    def update_version(
        self, version_id: str, fields: dict[str, Any]
    ) -> dict[str, Any]:
        if fields.get("status") == "published" and "published_at" not in fields:
            fields = {**fields, "published_at": _now()}
        rows = (
            self._client.table("product_versions")
            .update(fields)
            .eq("id", version_id)
            .execute()
            .data
        ) or []
        if not rows:
            raise NotFound(f"product_versions/{version_id}")
        return rows[0]

    def publish_version(
        self,
        version_id: str,
        chunks: list[dict[str, Any]],
        published_by: str | None = None,
    ) -> dict[str, Any]:
        try:
            data = (
                self._client.rpc(
                    "publish_version",
                    {
                        "p_version_id": version_id,
                        "p_chunks": chunks,
                        "p_published_by": published_by,
                    },
                )
                .execute()
                .data
            )
        except Exception as exc:
            if _pg_code(exc) == "P0001":
                raise PublishRejected(str(exc)) from exc
            if _pg_code(exc) == "P0002":
                raise NotFound(f"product_versions/{version_id}") from exc
            raise
        row = data[0] if isinstance(data, list) else data
        if not row:
            raise NotFound(f"product_versions/{version_id}")
        return row

    def list_publications(self, product_id: str) -> list[dict[str, Any]]:
        return self._rows(
            self._client.table("publications")
            .select("*")
            .eq("product_id", product_id)
            .order("published_at")
        )

    def published_product_count(self) -> int:
        response = (
            self._client.table("product_versions")
            .select("id", count="exact")
            .eq("status", "published")
            .execute()
        )
        return response.count or 0

    def get_source_document(self, document_id: str) -> dict[str, Any] | None:
        return self._one(
            self._client.table("source_documents")
            .select("*")
            .eq("id", document_id)
            .limit(1)
        )

    def find_source_document(self, sha256: str) -> dict[str, Any] | None:
        return self._one(
            self._client.table("source_documents")
            .select("*")
            .eq("sha256", sha256)
            .limit(1)
        )

    def create_source_document(
        self,
        *,
        filename: str,
        sha256: str,
        page_count: int,
        storage_path: str,
        uploaded_by: str | None = None,
    ) -> dict[str, Any]:
        row = {
            "filename": filename,
            "sha256": sha256,
            "page_count": page_count,
            "storage_path": storage_path,
            "uploaded_by": uploaded_by,
        }
        try:
            return (
                self._client.table("source_documents")
                .insert(row)
                .execute()
                .data[0]
            )
        except Exception as exc:
            _conflict_on_duplicate(exc, f"source_documents/{sha256}")

    def list_chunks(
        self, product_version_id: str | None = None
    ) -> list[dict[str, Any]]:
        query = self._client.table("chunks").select("*")
        if product_version_id is not None:
            query = query.eq("product_version_id", product_version_id)
        return self._rows(query.order("id"))

    def replace_chunks(
        self, product_version_id: str, chunks: list[dict[str, Any]]
    ) -> None:
        # shortcut: delete-then-insert is not atomic; ticket 10 pushes this into
        # a transaction/RPC with the publish gate.
        self._client.table("chunks").delete().eq(
            "product_version_id", product_version_id
        ).execute()
        if chunks:
            rows = [
                {**chunk, "product_version_id": product_version_id}
                for chunk in chunks
            ]
            self._client.table("chunks").insert(rows).execute()

    def match_chunks(
        self,
        query_embedding: list[float],
        *,
        k: int = 8,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        return self._client.rpc(
            "match_chunks",
            {
                "query_embedding": query_embedding,
                "filter": filters or {},
                "k": k,
            },
        ).execute().data or []

    def list_eval_cases(self, product_id: str) -> list[dict[str, Any]]:
        return self._rows(
            self._client.table("eval_cases")
            .select("*")
            .eq("product_id", product_id)
            .order("created_at")
        )

    def add_eval_case(
        self,
        *,
        product_id: str,
        question: str,
        expected_slug: str,
        expected_section: str,
    ) -> dict[str, Any]:
        row = {
            "product_id": product_id,
            "question": question,
            "expected_slug": expected_slug,
            "expected_section": expected_section,
        }
        return self._client.table("eval_cases").insert(row).execute().data[0]

    def list_holdings(self, user_id: str) -> list[dict[str, Any]]:
        return self._rows(
            self._client.table("user_products")
            .select("*")
            .eq("user_id", user_id)
            .order("opened_at")
        )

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
            "opened_at": opened_at,
            "status": status,
        }
        return self._client.table("user_products").insert(row).execute().data[0]
