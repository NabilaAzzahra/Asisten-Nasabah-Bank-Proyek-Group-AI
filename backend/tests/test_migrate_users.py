from __future__ import annotations

import contextlib
import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fakes import FakeRepo  # noqa: E402
from migrate_users import main, migrate_users  # noqa: E402

SCHEMA = """
CREATE TABLE users (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE TABLE user_products (
    user_id    TEXT NOT NULL,
    slug       TEXT NOT NULL,
    account_no TEXT NOT NULL,
    status     TEXT NOT NULL,
    opened_at  TEXT NOT NULL,
    PRIMARY KEY (user_id, slug)
);
"""


class FakeAdmin:
    def __init__(self, existing=(), fail_emails=(), page_cap=200, echo_hash=False) -> None:
        self.users = list(existing)
        self.created: list[dict] = []
        self.fail_emails = set(fail_emails)
        self.page_cap = page_cap
        self.echo_hash = echo_hash

    def list_users(self, *, page: int, per_page: int):
        size = min(per_page, self.page_cap)
        start = (page - 1) * size
        return self.users[start : start + size]

    def create_user(self, attributes: dict):
        if attributes["email"] in self.fail_emails:
            message = "rejected"
            if self.echo_hash:
                message += " " + attributes["password_hash"]
            raise ValueError(message)
        self.created.append(attributes)
        user = SimpleNamespace(
            id=f"auth-{len(self.created)}",
            email=attributes["email"],
            user_metadata=attributes.get("user_metadata"),
        )
        self.users.append(user)
        return SimpleNamespace(user=user)


def write_db(path: Path, users, holdings) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT INTO users (id, name, email, password_hash, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            users,
        )
        conn.executemany(
            "INSERT INTO user_products"
            " (user_id, slug, account_no, status, opened_at)"
            " VALUES (?, ?, ?, ?, ?)",
            holdings,
        )
        conn.commit()


USERS = [
    ("old-1", "Siti Aminah", "siti@example.com", "hash-one", "2026-01-01"),
    ("old-2", "Budi Santoso", "budi@example.com", "hash-two", "2026-01-02"),
]

HOLDINGS = [
    ("old-1", "tabungan-nusantara", "8000000001", "active", "2026-01-01"),
    ("old-1", "kartu-kredit-nusantara-gold", "8000000002", "active", "2026-01-01"),
    ("old-1", "deposito-nusantara-6-bulan", "8000000003", "active", "2026-01-01"),
    ("old-2", "tabungan-nusantara", "8000000004", "closed", "2026-01-02"),
]


class MigrateUsersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "app.db"
        write_db(self.db, USERS, HOLDINGS)
        self.repo = FakeRepo(Path(self.tmp.name), seed=False)

    def run_migration(self, admin=None):
        return migrate_users(
            self.db,
            "https://unused",
            "service-key",
            admin=admin or FakeAdmin(),
            repo=self.repo,
        )

    def test_migrates_users_with_old_hashes_and_holdings(self) -> None:
        admin = FakeAdmin()
        counts = self.run_migration(admin)

        self.assertEqual(
            counts,
            {
                "users": 2,
                "auth_created": 2,
                "auth_skipped": 0,
                "holdings_created": 4,
                "holdings_skipped": 0,
                "failed": 0,
            },
        )
        self.assertEqual(
            admin.created[0],
            {
                "email": "siti@example.com",
                "password_hash": "hash-one",
                "email_confirm": True,
                "user_metadata": {"name": "Siti Aminah", "legacy": "true"},
            },
        )
        self.assertEqual(len(self.repo.list_holdings("auth-1")), 3)
        self.assertEqual(
            self.repo.list_holdings("auth-2")[0]["status"], "closed"
        )

    def test_rerun_skips_accounts_and_holdings(self) -> None:
        admin = FakeAdmin()
        self.run_migration(admin)
        counts = self.run_migration(admin)

        self.assertEqual(counts["auth_created"], 0)
        self.assertEqual(counts["auth_skipped"], 2)
        self.assertEqual(counts["holdings_created"], 0)
        self.assertEqual(counts["holdings_skipped"], 4)
        self.assertEqual(len(admin.created), 2)

    def test_existing_auth_account_is_reused(self) -> None:
        admin = FakeAdmin(
            existing=[SimpleNamespace(id="already-there", email="SITI@example.com")]
        )
        counts = self.run_migration(admin)

        self.assertEqual(counts["auth_skipped"], 1)
        self.assertEqual(counts["auth_created"], 1)
        self.assertEqual(len(self.repo.list_holdings("already-there")), 3)
        self.assertEqual(
            [attrs["email"] for attrs in admin.created], ["budi@example.com"]
        )

    def test_existing_account_on_a_later_page_is_reused(self) -> None:
        admin = FakeAdmin(
            existing=[
                SimpleNamespace(id="u1", email="a@example.com"),
                SimpleNamespace(id="u2", email="b@example.com"),
                SimpleNamespace(id="u3", email="SITI@example.com"),
            ],
            page_cap=2,  # simulate a server that caps per_page
        )
        counts = self.run_migration(admin)

        self.assertEqual(counts["auth_skipped"], 1)
        self.assertEqual(counts["auth_created"], 1)
        self.assertEqual(len(self.repo.list_holdings("u3")), 3)

    def test_case_variant_email_reuses_the_first_account(self) -> None:
        self.db.unlink()
        write_db(
            self.db,
            [
                ("old-1", "Siti", "Siti@Example.com", "h1", "2026-01-01"),
                ("old-2", "Siti again", "siti@example.com", "h2", "2026-01-02"),
            ],
            [],
        )
        admin = FakeAdmin()
        counts = self.run_migration(admin)

        self.assertEqual(counts["auth_created"], 1)
        self.assertEqual(counts["auth_skipped"], 1)
        self.assertEqual(len(admin.created), 1)

    def test_exception_echoing_hash_is_redacted(self) -> None:
        admin = FakeAdmin(fail_emails={"siti@example.com"}, echo_hash=True)
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.run_migration(admin)

        self.assertNotIn("hash-one", err.getvalue())
        self.assertIn("<redacted>", err.getvalue())

    def test_one_failure_does_not_block_the_rest(self) -> None:
        admin = FakeAdmin(fail_emails={"siti@example.com"})
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            counts = self.run_migration(admin)

        self.assertEqual(counts["failed"], 1)
        self.assertEqual(counts["auth_created"], 1)
        self.assertIn("siti@example.com", err.getvalue())
        self.assertNotIn("hash-one", out.getvalue() + err.getvalue())

    def test_holdings_for_a_failed_account_are_not_migrated(self) -> None:
        admin = FakeAdmin(fail_emails={"siti@example.com"})
        with contextlib.redirect_stderr(io.StringIO()):
            self.run_migration(admin)

        # Siti never got an auth id, so only Budi's single holding exists.
        holdings = self.repo.list_holdings("auth-1")
        self.assertEqual(len(holdings), 1)
        self.assertEqual(holdings[0]["account_no"], "8000000004")

    def test_main_refuses_a_database_with_no_users(self) -> None:
        empty = Path(self.tmp.name) / "empty.db"
        write_db(empty, [], [])
        settings = SimpleNamespace(
            supabase_url="https://unused", supabase_service_key="service-key"
        )
        counts = {
            "users": 0,
            "auth_created": 0,
            "auth_skipped": 0,
            "holdings_created": 0,
            "holdings_skipped": 0,
            "failed": 0,
        }

        with (
            patch("migrate_users.load_settings", return_value=settings),
            patch("migrate_users.migrate_users", return_value=counts),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            exit_code = main(["--db", str(empty)])

        self.assertEqual(exit_code, 1)


if __name__ == "__main__":
    unittest.main()
