"""Prove an old Argon2 password still signs in after the Supabase import.

Run against the local Supabase stack, with the legacy database available:

    python scripts/verify_argon2_import.py
    python scripts/verify_argon2_import.py --db /secure/app.db

The script copies the legacy SQLite database, adds one synthetic user with a
known password and the legacy Argon2 parameters, runs the real migration, signs
in through GoTrue, checks the migrated holding, then removes the synthetic auth
user. A failed import or sign-in exits non-zero, which blocks cutover.

The legacy database is only read; the copy is deleted on exit.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import tempfile
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from argon2 import PasswordHasher  # noqa: E402

from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.repo import SupabaseRepo  # noqa: E402
from migrate_users import (  # noqa: E402
    existing_users,
    migrate_users,
    sqlite_holdings,
    sqlite_users,
)

# The legacy app's parameters, copied so the proof hashes exactly like it did.
_LEGACY_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)
PROOF_PASSWORD = "Argon2-Proof-123"
PROOF_HOLDING = "tabungan-nusantara"


def _copy_with_synthetic_user(
    source: Path, dest: Path, email: str, password: str
) -> None:
    """Copy the legacy database, keep only one synthetic user and holding.

    Existing rows are removed so the proof never imports real accounts into the
    local stack. The schema is the legacy one, so the copy still exercises the
    real migration path.
    """
    shutil.copy2(source, dest)
    with closing(sqlite3.connect(dest)) as conn:
        conn.execute("DELETE FROM sessions")
        conn.execute("DELETE FROM user_products")
        conn.execute("DELETE FROM users")
        conn.execute(
            "INSERT INTO users (id, name, email, password_hash, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                "arg2-proof",
                "Argon2 Proof",
                email,
                _LEGACY_HASHER.hash(password),
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.execute(
            "INSERT INTO user_products"
            " (user_id, slug, account_no, status, opened_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                "arg2-proof",
                PROOF_HOLDING,
                "8000000000",
                "active",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.commit()


def _remove_synthetic_user(
    admin: Any, email: str, sub: str | None
) -> None:
    """Delete the synthetic account and fail if it is still there."""
    if sub is None:
        sub = existing_users(admin).get(email.lower())
    if sub is not None:
        admin.delete_user(sub)
    if existing_users(admin).get(email.lower()) is not None:
        raise RuntimeError(f"synthetic user {email} still exists after cleanup")


def verify(db_path: Path, url: str, service_key: str, anon_key: str) -> str:
    """Run the proof; return the synthetic email that was removed."""
    from supabase import create_client

    email = f"argon2-proof-{uuid.uuid4().hex[:8]}@example.com"
    admin = create_client(url, service_key).auth.admin
    sub: str | None = None
    failed = False
    try:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "app.db"
            _copy_with_synthetic_user(db_path, copy, email, PROOF_PASSWORD)

            counts = migrate_users(copy, url, service_key)
            if counts["failed"]:
                raise RuntimeError(
                    f"{counts['failed']} import(s) failed; cutover is blocked"
                )
            if counts["auth_created"] != 1 or counts["holdings_created"] != 1:
                raise RuntimeError(f"unexpected import counts: {counts}")

            subs = existing_users(admin)
            missing = [
                user["email"]
                for user in sqlite_users(copy)
                if user["email"].lower() not in subs
            ]
            if missing:
                raise RuntimeError(f"accounts missing from GoTrue: {missing}")
            sub = subs.get(email.lower())
            if sub is None:
                raise RuntimeError("the synthetic account was not imported")

            repo = SupabaseRepo(url, service_key)
            for user in sqlite_users(copy):
                account = subs[user["email"].lower()]
                expected = {
                    row["slug"]
                    for row in sqlite_holdings(copy).get(user["id"], [])
                }
                actual = {row["slug"] for row in repo.list_holdings(account)}
                if actual != expected:
                    raise RuntimeError(
                        f"holdings differ for {user['email']}:"
                        f" imported={sorted(actual)} expected={sorted(expected)}"
                    )

            signed = create_client(url, anon_key).auth.sign_in_with_password(
                {"email": email, "password": PROOF_PASSWORD}
            )
            if signed.user.email.lower() != email.lower():
                raise RuntimeError("GoTrue signed in the wrong account")
            if PROOF_HOLDING not in {
                row["slug"] for row in repo.list_holdings(signed.user.id)
            }:
                raise RuntimeError("the signed-in account lost its holding")
    except Exception:
        failed = True
        raise
    finally:
        try:
            _remove_synthetic_user(admin, email, sub)
        except Exception as cleanup_exc:
            if not failed:
                raise
            print(
                f"warning: could not remove synthetic user {email}:"
                f" {type(cleanup_exc).__name__}: {cleanup_exc}",
                file=sys.stderr,
            )
    return email


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db",
        type=Path,
        default=REPO_ROOT / "data" / "app.db",
        help="legacy SQLite database (default: data/app.db)",
    )
    args = parser.parse_args(argv)

    settings = load_settings()
    if not settings.supabase_service_key:
        print("SUPABASE_SERVICE_KEY is not set", file=sys.stderr)
        return 1
    anon_key = os.getenv("SUPABASE_ANON_KEY", "")
    if not anon_key:
        print(
            "SUPABASE_ANON_KEY is not set; the proof must sign in like a user",
            file=sys.stderr,
        )
        return 1
    if not args.db.exists():
        print(
            f"{args.db} not found; keep the legacy database until verified",
            file=sys.stderr,
        )
        return 1

    try:
        email = verify(
            args.db,
            settings.supabase_url,
            settings.supabase_service_key,
            anon_key,
        )
    except Exception as exc:
        print(f"proof failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(
        f"proof passed: {email} signed in with its old Argon2 password;"
        " synthetic user removed"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
