"""Migrate users and their starter products from the old SQLite app.db.

Run once, after the Supabase stack is up, from the backend directory:

    SUPABASE_SERVICE_KEY=... python scripts/migrate_users.py

The password hash is passed through to GoTrue unchanged (Argon2), so migrated
accounts keep their old password. Safe to re-run: auth accounts are matched by
email and holdings by `(user_id, slug)`. Never prints password hashes.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.repo import Repository, SupabaseRepo  # noqa: E402

PAGE_SIZE = 200


def existing_users(admin: Any) -> dict[str, str]:
    """Map lowercased email -> auth user id.

    Pages until a page adds no new ids, so a server that caps `per_page`
    below PAGE_SIZE is still read to the end without looping forever.
    """
    found: dict[str, str] = {}
    seen: set[str] = set()
    page = 1
    while True:
        users = admin.list_users(page=page, per_page=PAGE_SIZE)
        new = [user for user in users if user.id not in seen]
        if not new:
            return found
        for user in new:
            seen.add(user.id)
            if user.email:
                found[user.email.lower()] = user.id
        page += 1


def sqlite_users(db_path: Path) -> list[sqlite3.Row]:
    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            "SELECT id, name, email, password_hash FROM users ORDER BY created_at, id"
        ).fetchall()


def sqlite_holdings(db_path: Path) -> dict[str, list[sqlite3.Row]]:
    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT user_id, slug, account_no, status, opened_at"
            " FROM user_products ORDER BY opened_at, slug"
        ).fetchall()
    grouped: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault(row["user_id"], []).append(row)
    return grouped


def migrate_users(
    db_path: Path,
    url: str,
    service_key: str,
    *,
    admin: Any | None = None,
    repo: Repository | None = None,
) -> dict[str, int]:
    counts = {
        "users": 0,
        "auth_created": 0,
        "auth_skipped": 0,
        "holdings_created": 0,
        "holdings_skipped": 0,
        "failed": 0,
    }
    if admin is None:
        from supabase import create_client

        admin = create_client(url, service_key).auth.admin
    if repo is None:
        repo = SupabaseRepo(url, service_key)

    existing = existing_users(admin)
    holdings_by_user = sqlite_holdings(db_path)

    for user in sqlite_users(db_path):
        counts["users"] += 1
        email = user["email"]
        try:
            sub = existing.get(email.lower())
            if sub is None:
                created = admin.create_user(
                    {
                        "email": email,
                        "password_hash": user["password_hash"],
                        "email_confirm": True,
                        # The signup trigger skips "legacy" users so their old
                        # holdings are the only ones they get.
                        "user_metadata": {"name": user["name"], "legacy": "true"},
                    }
                )
                sub = created.user.id
                existing[email.lower()] = sub
                counts["auth_created"] += 1
            else:
                counts["auth_skipped"] += 1

            held = {row["slug"] for row in repo.list_holdings(sub)}
            for row in holdings_by_user.get(user["id"], []):
                if row["slug"] in held:
                    counts["holdings_skipped"] += 1
                    continue
                repo.add_holding(
                    user_id=sub,
                    slug=row["slug"],
                    account_no=row["account_no"],
                    opened_at=row["opened_at"],
                    status=row["status"],
                )
                counts["holdings_created"] += 1
        except Exception as exc:  # keep going; one bad account must not block the rest
            counts["failed"] += 1
            # The hash must never reach the log, even if the SDK echoes the payload.
            detail = str(exc).replace(user["password_hash"], "<redacted>")
            print(f"failed {email}: {type(exc).__name__}: {detail}", file=sys.stderr)

    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db",
        type=Path,
        default=REPO_ROOT / "data" / "app.db",
        help="old SQLite database (default: data/app.db)",
    )
    args = parser.parse_args(argv)

    settings = load_settings()
    if not settings.supabase_service_key:
        print("SUPABASE_SERVICE_KEY is not set", file=sys.stderr)
        return 1
    if not args.db.exists():
        print(f"{args.db} not found", file=sys.stderr)
        return 1

    counts = migrate_users(
        args.db, settings.supabase_url, settings.supabase_service_key
    )
    print("migrated: " + ", ".join(f"{name}={value}" for name, value in counts.items()))
    if counts["users"] == 0:
        print(
            f"no users found in {args.db}; refusing to call this a cutover",
            file=sys.stderr,
        )
        return 1
    if counts["failed"]:
        return 1
    print(f"verify sign-in, then delete {args.db}; it is not part of the image.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
