from __future__ import annotations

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

from argon2 import PasswordHasher  # noqa: E402
from verify_argon2_import import (  # noqa: E402
    PROOF_HOLDING,
    PROOF_PASSWORD,
    _copy_with_synthetic_user,
    verify,
)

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
CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


def write_legacy(path: Path) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT INTO users VALUES (?, ?, ?, ?, ?)",
            ("real", "Real User", "real@example.com", "real-hash", "2026-01-01"),
        )
        conn.execute(
            "INSERT INTO user_products VALUES (?, ?, ?, ?, ?)",
            ("real", "deposito-nusantara-6-bulan", "8000000001", "active", "2026-01-01"),
        )
        conn.execute(
            "INSERT INTO sessions VALUES (?, ?, ?, ?)",
            ("token", "real", "2026-01-01", "2026-01-02"),
        )
        conn.commit()


class CopyWithSyntheticUserTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = Path(self.tmp.name) / "app.db"
        self.copy = Path(self.tmp.name) / "copy.db"
        write_legacy(self.source)

    def test_copy_keeps_only_the_synthetic_user_and_holding(self) -> None:
        _copy_with_synthetic_user(
            self.source, self.copy, "proof@example.com", PROOF_PASSWORD
        )

        with closing(sqlite3.connect(self.copy)) as conn:
            conn.row_factory = sqlite3.Row
            users = conn.execute("SELECT * FROM users").fetchall()
            holdings = conn.execute("SELECT * FROM user_products").fetchall()
            sessions = conn.execute("SELECT * FROM sessions").fetchall()

        self.assertEqual(len(users), 1)
        self.assertEqual(users[0]["email"], "proof@example.com")
        self.assertEqual(len(holdings), 1)
        self.assertEqual(holdings[0]["slug"], PROOF_HOLDING)
        self.assertEqual(sessions, [])
        self.assertTrue(
            PasswordHasher(
                time_cost=3,
                memory_cost=65536,
                parallelism=2,
                hash_len=32,
                salt_len=16,
            ).verify(users[0]["password_hash"], PROOF_PASSWORD)
        )

    def test_source_database_is_unchanged(self) -> None:
        _copy_with_synthetic_user(
            self.source, self.copy, "proof@example.com", PROOF_PASSWORD
        )

        with closing(sqlite3.connect(self.source)) as conn:
            users = conn.execute("SELECT email FROM users").fetchall()

        self.assertEqual(users, [("real@example.com",)])


class VerifyCleanupTest(unittest.TestCase):
    def test_cleanup_removes_synthetic_user_when_sign_in_fails(self) -> None:
        admin = FakeAdmin()
        state: dict[str, str] = {}

        def copy_with_synthetic_user(db, dest, email, password) -> None:
            state["email"] = email
            admin.users[email.lower()] = "synthetic-sub"

        def sign_in_fails(*_args, **_kwargs):
            raise RuntimeError("bad password")

        def create_client(_url, key):
            if key == "anon-key":
                return SimpleNamespace(
                    auth=SimpleNamespace(sign_in_with_password=sign_in_fails)
                )
            return SimpleNamespace(auth=SimpleNamespace(admin=admin))

        with (
            patch("supabase.create_client", side_effect=create_client),
            patch(
                "verify_argon2_import._copy_with_synthetic_user",
                side_effect=copy_with_synthetic_user,
            ),
            patch(
                "verify_argon2_import.migrate_users",
                return_value={
                    "users": 1,
                    "auth_created": 1,
                    "auth_skipped": 0,
                    "holdings_created": 1,
                    "holdings_skipped": 0,
                    "failed": 0,
                },
            ),
            patch(
                "verify_argon2_import.sqlite_users",
                side_effect=lambda _db: [
                    {"id": "arg2-proof", "email": state["email"]}
                ],
            ),
            patch("verify_argon2_import.sqlite_holdings", return_value={}),
            patch(
                "verify_argon2_import.SupabaseRepo",
                return_value=SimpleNamespace(list_holdings=lambda _sub: []),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "bad password"):
                verify(Path("unused.db"), "http://localhost", "service-key", "anon-key")

        self.assertEqual(admin.users, {})
        self.assertEqual(admin.deleted, ["synthetic-sub"])


class FakeAdmin:
    def __init__(self) -> None:
        self.users: dict[str, str] = {}
        self.deleted: list[str] = []

    def list_users(self, page: int, per_page: int):
        if page > 1:
            return []
        return [
            SimpleNamespace(id=sub, email=email)
            for email, sub in self.users.items()
        ]

    def delete_user(self, sub: str) -> None:
        self.deleted.append(sub)
        for email, value in list(self.users.items()):
            if value == sub:
                del self.users[email]


if __name__ == "__main__":
    unittest.main()
