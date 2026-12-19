"""HTTP API: the mock profile, the catalog, admin reads, and streaming chat.

Supabase issues the access token; the browser sends it as a Bearer header via the
same-origin proxy. The cookie session is gone on purpose.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
from contextlib import asynccontextmanager
from typing import Callable, Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .auth import (
    Identity,
    JwtVerifier,
    TokenVerifier,
    is_analyst,
    missing_analyst_accounts,
    require_analyst,
    require_user,
    sync_reserved_analyst_emails,
)
from .catalog import holdings, public_catalog
from .config import Settings, load_settings
from .embeddings import Embedder
from .engine import stream_answer
from .ingestion import (
    DraftWriter,
    ExtractedDocument,
    LlmDraftWriter,
    assemble_markdown,
    citations,
    extract_pdf,
    preview_chunks,
    validate_draft,
)
from .omniroute import AsyncChatClient, ChatClient
from .publish import run_gate, smoke_check
from .repo import (
    PUBLISHABLE_STATUSES,
    Conflict,
    NotFound,
    PublishRejected,
    Repository,
    SupabaseRepo,
)
from .retrieval import Retriever
from .seed import seed_baked_products
from .storage import DocumentStore, SupabaseStorage

DISCLAIMER = "Demo — seluruh produk dan data bersifat fiktif."
SLUG_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]*")
PRODUCT_STATUSES = ("active", "discontinued")
MAX_PDF_BYTES = 20 * 1024 * 1024


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=6000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)


class DraftUpdate(BaseModel):
    markdown: str = Field(min_length=1, max_length=200_000)


class ProductUpdate(BaseModel):
    product: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=60)
    category: str = Field(min_length=1, max_length=60)
    status: Literal["active", "discontinued"]


def _repo(request: Request) -> Repository:
    repo = request.app.state.repo
    if repo is None:
        raise HTTPException(status_code=503, detail="Penyimpanan belum dikonfigurasi.")
    return repo


def _document_store(request: Request) -> DocumentStore:
    store = request.app.state.document_store
    if store is None:
        raise HTTPException(
            status_code=503, detail="Penyimpanan berkas belum dikonfigurasi."
        )
    return store


def _embedder(request: Request) -> Embedder:
    encoder = getattr(request.app.state, "embedder", None)
    if encoder is None:
        raise HTTPException(
            status_code=503, detail="Embedding belum dikonfigurasi."
        )
    return encoder


def _draft(version: dict, chunks: list[dict]) -> dict:
    return {
        "id": version["id"],
        "version": version["version"],
        "status": version["status"],
        "markdown": version["markdown"],
        "source_document_id": version.get("source_document_id"),
        "contract_errors": version["contract_errors"],
        "citations": citations(version["markdown"]),
        "chunks": chunks,
    }


def _version_slug(repo: Repository, version: dict) -> str:
    product = repo.get_product_by_id(version["product_id"])
    if product is None:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan.")
    return product["slug"]


def _create_draft_version(repo: Repository, **fields) -> dict:
    """Insert a draft, retrying once if another upload took the version number."""
    for attempt in (1, 2):
        versions = repo.list_versions(fields["product_id"])
        version = max((row["version"] for row in versions), default=0) + 1
        try:
            return repo.create_version(version=version, **fields)
        except Conflict:
            if attempt == 2:
                raise HTTPException(
                    status_code=409,
                    detail="Nomor versi bentrok; unggah ulang.",
                )


def _reload_retriever(request: Request) -> None:
    reload = getattr(request.app.state.retriever, "reload", None)
    if callable(reload):
        try:
            reload()
        except Exception:
            # Rows are committed; health will report the stale count.
            request.app.state.cache_ok = False
        else:
            request.app.state.cache_ok = True


def create_app(
    settings: Settings | None = None,
    *,
    retriever: Retriever | None = None,
    chat_client: AsyncChatClient | None = None,
    verifier: TokenVerifier | None = None,
    repo: Repository | None = None,
    draft_writer: DraftWriter | None = None,
    document_store: DocumentStore | None = None,
    extractor: Callable[[bytes], ExtractedDocument] | None = None,
    embedder: Embedder | None = None,
) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        data = repo
        encoder = embedder
        if data is None and settings.supabase_service_key:
            data = SupabaseRepo(settings.supabase_url, settings.supabase_service_key)
            encoder = encoder or Embedder(
                settings.embedding_model, settings.embedding_device
            )
            for slug in seed_baked_products(
                data, settings.content_dir, encoder
            ):
                print(f"seed: seeded or repaired {slug}", file=sys.stderr)
        app.state.repo = data

        if retriever is not None:
            app.state.retriever = retriever
        else:
            if data is None:
                raise RuntimeError(
                    "SUPABASE_SERVICE_KEY is required to build the retriever"
                )
            encoder = encoder or Embedder(
                settings.embedding_model, settings.embedding_device
            )
            app.state.retriever = Retriever(settings, data, encoder)
        app.state.embedder = encoder
        if app.state.embedder is None and data is not None:
            app.state.embedder = Embedder(
                settings.embedding_model, settings.embedding_device
            )

        app.state.chat_client = chat_client or AsyncChatClient(
            settings.omniroute_url, settings.omniroute_key, settings.chat_model
        )
        app.state.draft_writer = draft_writer or LlmDraftWriter(
            ChatClient(
                settings.omniroute_url, settings.omniroute_key, settings.chat_model
            )
        )
        app.state.document_store = document_store
        if app.state.document_store is None and settings.supabase_service_key:
            app.state.document_store = SupabaseStorage(
                settings.supabase_url, settings.supabase_service_key
            )
        app.state.extractor = extractor or extract_pdf

        if settings.supabase_service_key:
            from supabase import create_client

            client = create_client(
                settings.supabase_url, settings.supabase_service_key
            )
            # Fail closed: a stale blocklist would let an Analyst email self-register.
            try:
                sync_reserved_analyst_emails(
                    settings.analyst_emails, client=client
                )
            except Exception as exc:
                raise RuntimeError(
                    "could not sync ANALYST_EMAILS to the signup blocklist"
                ) from exc

            try:
                missing = missing_analyst_accounts(
                    settings.analyst_emails, admin=client.auth.admin
                )
            except Exception as exc:  # a failed check must not stop the service
                print(
                    f"warning: could not verify ANALYST_EMAILS: {exc}",
                    file=sys.stderr,
                )
            else:
                for email in missing:
                    print(
                        f"warning: ANALYST_EMAILS lists {email} but no account"
                        " exists; create it before that Analyst signs in",
                        file=sys.stderr,
                    )
        yield

    app = FastAPI(title="BNS Nusa API", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.verifier = verifier or JwtVerifier(settings.supabase_jwks_url)
    app.state.repo = repo
    app.state.publish_lock = threading.Lock()
    app.state.smoke = None
    app.state.cache_ok = True

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @app.get("/api/health")
    def health(request: Request):
        base = {
            "chat_model": settings.chat_model,
            "disclaimer": DISCLAIMER,
            "build": settings.version,
        }
        repo = request.app.state.repo
        if repo is None:
            return JSONResponse(
                status_code=503,
                content={
                    **base,
                    "status": "degraded",
                    "datastore": "unconfigured",
                    "published_products": 0,
                },
            )
        try:
            published = repo.published_product_count()
            served_chunks = len(repo.list_chunks())
        except Exception:  # health must never crash on a datastore hiccup
            return JSONResponse(
                status_code=503,
                content={
                    **base,
                    "status": "degraded",
                    "datastore": "unreachable",
                    "published_products": 0,
                },
            )
        retriever = getattr(request.app.state, "retriever", None)
        cached_chunks = getattr(retriever, "chunk_count", None)
        healthy = (
            cached_chunks is not None
            and cached_chunks == served_chunks
            and request.app.state.cache_ok
        )
        return {
            **base,
            "status": "ok" if healthy else "degraded",
            "datastore": "ok",
            "published_products": published,
            "chunks": {"cached": cached_chunks, "served": served_chunks},
            "smoke": getattr(request.app.state, "smoke", None),
        }

    @app.get("/api/me")
    def me(request: Request, identity: Identity = Depends(require_user)):
        data = _repo(request)
        analyst = is_analyst(
            identity, request.app.state.settings.analyst_emails
        )
        return {
            "user": {
                "name": identity.name,
                "email": identity.email,
                "role": "analyst" if analyst else None,
            },
            "products": holdings(
                data.list_holdings(identity.sub), data.list_products()
            ),
            "disclaimer": DISCLAIMER,
        }

    @app.get("/api/catalog")
    def catalog(request: Request):
        return {
            "products": public_catalog(_repo(request).list_published_products()),
            "disclaimer": DISCLAIMER,
        }

    @app.get("/api/admin/products")
    def admin_products(
        request: Request, _: Identity = Depends(require_analyst)
    ):
        data = _repo(request)
        return {
            "products": [
                {**product, "versions": data.list_versions(product["id"])}
                for product in data.list_products()
            ]
        }

    @app.put("/api/admin/products/{product_id}")
    def admin_update_product(
        product_id: str,
        payload: ProductUpdate,
        request: Request,
        _: Identity = Depends(require_analyst),
    ):
        repo = _repo(request)
        # Same lock as publishing: an identity change must not interleave with
        # a Publication that is rebuilding the served Chunks.
        with request.app.state.publish_lock:
            try:
                product = repo.update_product(
                    product_id,
                    product=payload.product,
                    code=payload.code,
                    category=payload.category,
                    status=payload.status,
                )
            except NotFound as exc:
                raise HTTPException(
                    status_code=404, detail="Produk tidak ditemukan."
                ) from exc
            except Conflict as exc:
                raise HTTPException(
                    status_code=409,
                    detail=f"Kode produk {payload.code} sudah dipakai.",
                ) from exc
            _reload_retriever(request)
        return {
            **product,
            "versions": repo.list_versions(product_id),
        }

    @app.delete("/api/admin/products/{product_id}", status_code=204)
    def admin_delete_product(
        product_id: str,
        request: Request,
        _: Identity = Depends(require_analyst),
    ):
        repo = _repo(request)
        # Same lock as publishing: a delete must not interleave with a
        # Publication that is rebuilding the served Chunks.
        with request.app.state.publish_lock:
            if repo.get_product_by_id(product_id) is None:
                raise HTTPException(
                    status_code=404, detail="Produk tidak ditemukan."
                )
            try:
                repo.remove_product(product_id)
            except NotFound as exc:
                raise HTTPException(
                    status_code=404, detail="Produk tidak ditemukan."
                ) from exc
            _reload_retriever(request)
        return Response(status_code=204)

    @app.post("/api/admin/documents")
    def admin_upload_document(
        request: Request,
        file: UploadFile = File(...),
        product: str = Form(..., min_length=1, max_length=200),
        slug: str = Form(..., min_length=1, max_length=120),
        code: str = Form(..., min_length=1, max_length=60),
        category: str = Form(..., min_length=1, max_length=60),
        status: str = Form("active"),
        effective_date: str = Form(""),
        currency: str = Form(""),
        audience: str = Form(""),
        disclaimer: str = Form(""),
        identity: Identity = Depends(require_analyst),
    ):
        filename = file.filename or "dokumen.pdf"
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Berkas harus berformat PDF.")
        if not SLUG_PATTERN.fullmatch(slug):
            raise HTTPException(
                status_code=400,
                detail="Slug hanya boleh huruf kecil, angka, dan tanda hubung.",
            )
        if status not in PRODUCT_STATUSES:
            raise HTTPException(
                status_code=400,
                detail=f"Status harus salah satu dari {PRODUCT_STATUSES}.",
            )

        data = file.file.read(MAX_PDF_BYTES + 1)
        if not data:
            raise HTTPException(status_code=400, detail="Berkas kosong.")
        if len(data) > MAX_PDF_BYTES:
            raise HTTPException(status_code=413, detail="Berkas terlalu besar.")

        repo = _repo(request)
        store = _document_store(request)
        # An existing Product owns its identity; the upload form only creates one.
        row = repo.get_product(slug)
        if row is None and slug in repo.deleted_slugs():
            raise HTTPException(
                status_code=409,
                detail="Slug produk ini sudah dihapus dan tidak bisa dipakai lagi.",
            )
        record = row or {
            "product": product,
            "code": code,
            "category": category,
            "status": status,
        }
        try:
            extracted = request.app.state.extractor(data)
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail="PDF tidak dapat dibaca."
            ) from exc

        metadata = {
            "product": record["product"],
            "slug": slug,
            "code": record["code"],
            "category": record["category"],
            "status": record["status"],
            "effective_date": effective_date,
            "currency": currency,
            "audience": audience,
            "disclaimer": disclaimer,
        }
        try:
            body = request.app.state.draft_writer.write(
                extracted, record["product"]
            )
        except Exception as exc:
            raise HTTPException(
                status_code=502, detail="Gagal menyusun draf dari PDF."
            ) from exc
        markdown = assemble_markdown(metadata, body)
        errors = validate_draft(markdown, slug, extracted.page_count)

        sha256 = hashlib.sha256(data).hexdigest()
        source_document = repo.find_source_document(sha256)
        if source_document is None:
            path = f"{sha256}.pdf"
            store.put(path, data)
            try:
                source_document = repo.create_source_document(
                    filename=filename,
                    sha256=sha256,
                    page_count=extracted.page_count,
                    storage_path=path,
                    uploaded_by=identity.sub,
                )
            except Conflict:
                source_document = repo.find_source_document(sha256)
                if source_document is None:
                    raise HTTPException(
                        status_code=409, detail="Berkas bentrok; unggah ulang."
                    )

        if row is None:
            try:
                row = repo.create_product(
                    slug=slug,
                    product=product,
                    code=code,
                    category=category,
                    status=status,
                )
            except Conflict:
                row = repo.get_product(slug)
                if row is None:
                    if not any(
                        item["code"].lower() == code.lower()
                        for item in repo.list_products()
                    ):
                        raise
                    raise HTTPException(
                        status_code=409,
                        detail=f"Kode produk {code} sudah dipakai.",
                    )
        version = _create_draft_version(
            repo,
            product_id=row["id"],
            markdown=markdown,
            status="draft",
            contract_errors=errors,
            source_document_id=source_document["id"],
            created_by=identity.sub,
        )
        return _draft(version, preview_chunks(markdown, slug))

    @app.get("/api/admin/versions/{version_id}")
    def admin_version(
        version_id: str,
        request: Request,
        _: Identity = Depends(require_analyst),
    ):
        repo = _repo(request)
        version = repo.get_version(version_id)
        if version is None:
            raise HTTPException(status_code=404, detail="Draf tidak ditemukan.")
        return _draft(
            version, preview_chunks(version["markdown"], _version_slug(repo, version))
        )

    @app.put("/api/admin/versions/{version_id}")
    def admin_update_version(
        version_id: str,
        payload: DraftUpdate,
        request: Request,
        _: Identity = Depends(require_analyst),
    ):
        repo = _repo(request)
        version = repo.get_version(version_id)
        if version is None:
            raise HTTPException(status_code=404, detail="Draf tidak ditemukan.")
        if version["status"] != "draft":
            raise HTTPException(
                status_code=409, detail="Hanya draf yang dapat diubah."
            )
        slug = _version_slug(repo, version)
        source_id = version.get("source_document_id")
        document = repo.get_source_document(source_id) if source_id else None
        errors = validate_draft(
            payload.markdown, slug, document["page_count"] if document else None
        )
        updated = repo.update_version(
            version_id,
            {"markdown": payload.markdown, "contract_errors": errors},
        )
        return _draft(updated, preview_chunks(payload.markdown, slug))

    @app.get("/api/admin/versions/{version_id}/preview")
    def admin_preview(
        version_id: str,
        request: Request,
        _: Identity = Depends(require_analyst),
    ):
        repo = _repo(request)
        version = repo.get_version(version_id)
        if version is None:
            raise HTTPException(status_code=404, detail="Draf tidak ditemukan.")
        product = repo.get_product_by_id(version["product_id"])
        if product is None:
            raise HTTPException(status_code=404, detail="Produk tidak ditemukan.")

        result = run_gate(repo, settings, _embedder(request), version, product)
        return {
            "ok": result.ok,
            "contract_errors": result.errors,
            "questions": result.questions,
            "chunks": (
                preview_chunks(version["markdown"], product["slug"])
                if not result.errors
                else []
            ),
        }

    @app.post("/api/admin/versions/{version_id}/publish")
    def admin_publish(
        version_id: str,
        request: Request,
        identity: Identity = Depends(require_analyst),
    ):
        repo = _repo(request)
        version = repo.get_version(version_id)
        if version is None:
            raise HTTPException(status_code=404, detail="Draf tidak ditemukan.")
        if version["status"] not in PUBLISHABLE_STATUSES:
            raise HTTPException(
                status_code=409,
                detail="Hanya draf atau versi arsip yang dapat dipublikasikan.",
            )
        product = repo.get_product_by_id(version["product_id"])
        if product is None:
            raise HTTPException(status_code=404, detail="Produk tidak ditemukan.")

        with request.app.state.publish_lock:
            # Re-read under the lock so concurrent publishes cannot interleave.
            version = repo.get_version(version_id)
            if version["status"] not in PUBLISHABLE_STATUSES:
                raise HTTPException(
                    status_code=409,
                    detail="Versi ini sudah dipublikasikan.",
                )
            result = run_gate(
                repo,
                settings,
                _embedder(request),
                version,
                product,
                persist_cases=True,
            )
            if not result.ok:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "message": "Draf belum lolos gerbang publikasi.",
                        "reason": "contract" if result.errors else "retrieval",
                        "contract_errors": result.errors,
                        "questions": result.questions,
                    },
                )
            try:
                published = repo.publish_version(
                    version_id, result.rows, published_by=identity.sub
                )
            except PublishRejected as exc:
                raise HTTPException(
                    status_code=409,
                    detail="Versi ini sudah dipublikasikan.",
                ) from exc
            _reload_retriever(request)
            try:
                request.app.state.smoke = smoke_check(
                    repo, settings, request.app.state.retriever, product
                )
            except Exception as exc:
                request.app.state.smoke = {
                    "product": product["slug"],
                    "ok": False,
                    "error": str(exc),
                }

        return {
            **_draft(
                published, preview_chunks(published["markdown"], product["slug"])
            ),
            "gate": {"ok": result.ok, "questions": result.questions},
        }

    @app.post("/api/chat")
    async def chat(
        payload: ChatRequest,
        request: Request,
        _: Identity = Depends(require_user),
    ):
        question = payload.question.strip()
        if not question:
            raise HTTPException(status_code=400, detail="Pertanyaan kosong.")

        history = [
            {"role": message.role, "content": message.content}
            for message in payload.history[-(settings.max_history_turns * 2) :]
        ]

        async def events():
            try:
                async for event in stream_answer(
                    question,
                    retriever=app.state.retriever,
                    client=app.state.chat_client,
                    settings=settings,
                    history=history,
                ):
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            except Exception as exc:  # never leak a stack trace into the stream
                payload_error = {
                    "type": "error",
                    "message": "Terjadi kesalahan saat memproses pertanyaan.",
                    "detail": str(exc)[:300],
                }
                yield f"data: {json.dumps(payload_error, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app
