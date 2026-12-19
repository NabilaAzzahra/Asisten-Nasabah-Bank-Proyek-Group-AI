"""Private object storage for uploaded PDFs.

Only the backend's service_role key touches the bucket; the browser never gets a
signed URL. The bucket is created by the `documents` migration.
"""

from __future__ import annotations

from typing import Protocol

BUCKET = "documents"


class DocumentStore(Protocol):
    def put(self, path: str, data: bytes) -> None: ...


class SupabaseStorage:
    def __init__(self, url: str, service_key: str) -> None:
        from supabase import create_client

        self._bucket = create_client(url, service_key).storage.from_(BUCKET)

    def put(self, path: str, data: bytes) -> None:
        # Re-uploading the same bytes (same sha256 path) is harmless.
        self._bucket.upload(
            path,
            data,
            {"content-type": "application/pdf", "upsert": "true"},
        )
