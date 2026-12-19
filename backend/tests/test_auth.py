from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.auth import (  # noqa: E402
    Identity,
    InvalidToken,
    JwtVerifier,
    is_analyst,
    missing_analyst_accounts,
    sync_reserved_analyst_emails,
)


class StubJwks:
    def __init__(self, key) -> None:
        self.key = key

    def get_signing_key_from_jwt(self, token: str):
        return SimpleNamespace(key=self.key)


class JwtVerifierTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.private_key = rsa.generate_private_key(
            public_exponent=65537, key_size=2048
        )
        cls.jwks = StubJwks(cls.private_key.public_key())
        cls.verifier = JwtVerifier("https://unused/jwks", jwks=cls.jwks)

    def token(self, **overrides) -> str:
        payload = {
            "sub": "user-1",
            "aud": "authenticated",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
            "email": "siti@example.com",
            "user_metadata": {"name": "Siti Aminah"},
            "app_metadata": {"role": "analyst", "team": "ops"},
        }
        payload.update(overrides)
        return jwt.encode(payload, self.private_key, algorithm="RS256")

    def test_valid_token_returns_identity(self) -> None:
        identity = self.verifier.verify(self.token())
        self.assertEqual(
            identity,
            Identity(
                sub="user-1",
                email="siti@example.com",
                name="Siti Aminah",
            ),
        )

    def test_unknown_key_is_rejected(self) -> None:
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        token = jwt.encode(
            {"sub": "x", "aud": "authenticated", "exp": 9999999999},
            other,
            algorithm="RS256",
        )
        with self.assertRaises(InvalidToken):
            self.verifier.verify(token)

    def test_expired_token_is_rejected(self) -> None:
        token = self.token(
            exp=datetime.now(timezone.utc) - timedelta(minutes=1)
        )
        with self.assertRaises(InvalidToken):
            self.verifier.verify(token)

    def test_wrong_audience_is_rejected(self) -> None:
        with self.assertRaises(InvalidToken):
            self.verifier.verify(self.token(aud="other"))

    def test_missing_exp_is_rejected(self) -> None:
        token = self.token()
        payload = jwt.decode(token, options={"verify_signature": False})
        payload.pop("exp")
        token = jwt.encode(payload, self.private_key, algorithm="RS256")
        with self.assertRaises(InvalidToken):
            self.verifier.verify(token)

    def test_issuer_is_not_checked(self) -> None:
        identity = self.verifier.verify(
            self.token(iss="http://localhost:54321/auth/v1")
        )
        self.assertEqual(identity.sub, "user-1")

    def test_name_falls_back_to_email(self) -> None:
        identity = self.verifier.verify(self.token(user_metadata={}))
        self.assertEqual(identity.name, "siti@example.com")


class FakeAdmin:
    def __init__(self, users: list[SimpleNamespace]) -> None:
        self.users = users
        self.pages: list[tuple[int, int]] = []

    def list_users(self, *, page: int, per_page: int) -> list[SimpleNamespace]:
        self.pages.append((page, per_page))
        return self.users if page == 1 else []


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def rpc(self, name: str, params: dict):
        self.calls.append((name, params))
        return self

    def execute(self):
        return self


class AnalystConfigTest(unittest.TestCase):
    def test_is_analyst_matches_email_case_insensitively(self) -> None:
        identity = Identity(
            sub="u1", email="Boss@Example.com", name="Boss"
        )
        self.assertTrue(is_analyst(identity, (" boss@example.com ",)))
        self.assertFalse(is_analyst(identity, ("other@example.com",)))

    def test_missing_analyst_accounts_reports_only_unlisted_accounts(self) -> None:
        admin = FakeAdmin(
            [
                SimpleNamespace(id="u1", email="Boss@Example.com"),
                SimpleNamespace(id="u2", email="other@example.com"),
            ]
        )

        missing = missing_analyst_accounts(
            ("boss@example.com", "new@example.com"),
            admin=admin,
        )

        self.assertEqual(missing, ("new@example.com",))

    def test_empty_email_list_skips_the_admin_api(self) -> None:
        admin = FakeAdmin([])
        self.assertEqual(
            missing_analyst_accounts((), admin=admin),
            (),
        )
        self.assertEqual(admin.pages, [])

    def test_sync_passes_the_raw_emails_to_the_atomic_rpc(self) -> None:
        client = FakeClient()

        sync_reserved_analyst_emails(
            (" Boss@Example.com ", "other@example.com"), client=client
        )

        self.assertEqual(
            client.calls,
            [
                (
                    "sync_reserved_analyst_emails",
                    {"p_emails": [" Boss@Example.com ", "other@example.com"]},
                )
            ],
        )

    def test_sync_with_no_emails_still_clears_the_table(self) -> None:
        client = FakeClient()

        sync_reserved_analyst_emails((), client=client)

        self.assertEqual(
            client.calls,
            [("sync_reserved_analyst_emails", {"p_emails": []})],
        )


if __name__ == "__main__":
    unittest.main()
