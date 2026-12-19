"""Seed the 15 baked products into Supabase. Safe to re-run: skips by slug."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import load_settings  # noqa: E402
from app.embeddings import Embedder  # noqa: E402
from app.repo import SupabaseRepo  # noqa: E402
from app.seed import seed_products  # noqa: E402


def main() -> int:
    settings = load_settings()
    if not settings.supabase_service_key:
        print("SUPABASE_SERVICE_KEY is not set", file=sys.stderr)
        return 1

    repo = SupabaseRepo(settings.supabase_url, settings.supabase_service_key)
    embedder = Embedder(settings.embedding_model, settings.embedding_device)
    counts = seed_products(repo, settings.content_dir, embedder)
    print(
        "seeded: "
        + ", ".join(f"{name}={count}" for name, count in counts.items())
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
