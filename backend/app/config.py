from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def _env_path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    return Path(raw).expanduser().resolve() if raw else default


def _env_list(name: str, default: str = "") -> tuple[str, ...]:
    return tuple(
        item.strip() for item in os.getenv(name, default).split(",") if item.strip()
    )


@dataclass(frozen=True)
class Settings:
    content_dir: Path
    embedding_model: str
    embedding_device: str
    top_k: int
    dense_candidates: int
    bm25_candidates: int
    rrf_k: int
    min_dense_similarity: float
    product_boost: float
    comparison_per_product: int
    omniroute_url: str
    omniroute_key: str
    chat_model: str
    eval_model: str
    chat_temperature: float
    max_context_chunks: int
    allowed_origins: tuple[str, ...]
    max_history_turns: int
    supabase_url: str
    supabase_service_key: str
    supabase_jwks_url: str
    analyst_emails: tuple[str, ...]
    version: str


def load_settings() -> Settings:
    supabase_url = os.getenv("SUPABASE_URL", "http://127.0.0.1:54321").rstrip("/")
    return Settings(
        content_dir=_env_path("CONTENT_DIR", REPO_ROOT / "content"),
        embedding_model=os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-base"),
        embedding_device=os.getenv("EMBEDDING_DEVICE", "cpu"),
        top_k=int(os.getenv("RETRIEVAL_TOP_K", "8")),
        dense_candidates=int(os.getenv("DENSE_CANDIDATES", "20")),
        bm25_candidates=int(os.getenv("BM25_CANDIDATES", "20")),
        rrf_k=int(os.getenv("RRF_K", "60")),
        min_dense_similarity=float(os.getenv("MIN_DENSE_SIM", "0.80")),
        product_boost=float(os.getenv("PRODUCT_BOOST", "0.35")),
        comparison_per_product=int(os.getenv("COMPARISON_PER_PRODUCT", "2")),
        omniroute_url=os.getenv(
            "OMNIROUTE_URL", "http://localhost:20128/v1"
        ).rstrip("/"),
        omniroute_key=os.getenv("OMNIROUTE_KEY", ""),
        chat_model=os.getenv("CHAT_MODEL", "auto/smart"),
        eval_model=os.getenv("EVAL_MODEL", ""),
        chat_temperature=float(os.getenv("CHAT_TEMPERATURE", "0.2")),
        max_context_chunks=int(os.getenv("MAX_CONTEXT_CHUNKS", "8")),
        allowed_origins=_env_list("ALLOWED_ORIGINS", "http://localhost:3000"),
        max_history_turns=int(os.getenv("MAX_HISTORY_TURNS", "6")),
        supabase_url=supabase_url,
        supabase_service_key=os.getenv("SUPABASE_SERVICE_KEY", ""),
        supabase_jwks_url=os.getenv("SUPABASE_JWKS_URL", "")
        or f"{supabase_url}/auth/v1/.well-known/jwks.json",
        analyst_emails=_env_list("ANALYST_EMAILS"),
        # Baked into the image by CI; "dev" when running from a checkout.
        version=os.getenv("APP_VERSION", "dev"),
    )
