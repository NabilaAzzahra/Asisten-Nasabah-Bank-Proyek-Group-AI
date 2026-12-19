"""Verify Supabase access tokens against the project JWKS.

The JWKS client caches keys by `kid` and refetches when it sees an unknown `kid`,
so a key rotation does not lock users out. `iss` is not checked: the same project
can be reached at different hosts (localhost, compose gateway, cloud URL).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import jwt
from fastapi import Depends, HTTPException, Request
from jwt import PyJWKClient

ALGORITHMS = ("ES256", "RS256")
AUDIENCE = "authenticated"


class InvalidToken(Exception):
    """The token is missing, malformed, expired, or signed by an unknown key."""


@dataclass(frozen=True)
class Identity:
    sub: str
    email: str
    name: str


class TokenVerifier(Protocol):
    def verify(self, token: str) -> Identity: ...


class JwtVerifier:
    def __init__(self, jwks_url: str, *, jwks: PyJWKClient | None = None) -> None:
        self._jwks = jwks or PyJWKClient(jwks_url, cache_keys=True)

    def verify(self, token: str) -> Identity:
        try:
            key = self._jwks.get_signing_key_from_jwt(token).key
            payload = jwt.decode(
                token,
                key,
                algorithms=list(ALGORITHMS),
                audience=AUDIENCE,
                options={"require": ["exp", "sub", "aud"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidToken(str(exc)) from exc

        user_metadata: dict[str, Any] = payload.get("user_metadata") or {}
        email = payload.get("email") or ""
        return Identity(
            sub=payload["sub"],
            email=email,
            name=user_metadata.get("name") or email,
        )


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Silakan masuk terlebih dahulu.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_user(request: Request) -> Identity:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthorized()
    verifier: TokenVerifier = request.app.state.verifier
    try:
        return verifier.verify(token)
    except InvalidToken as exc:
        raise _unauthorized() from exc


def require_analyst(
    request: Request, identity: Identity = Depends(require_user)
) -> Identity:
    emails = request.app.state.settings.analyst_emails
    if not is_analyst(identity, emails):
        raise HTTPException(status_code=403, detail="Akses khusus analis.")
    return identity


def is_analyst(identity: Identity, emails: tuple[str, ...]) -> bool:
    wanted = {email.strip().lower() for email in emails if email.strip()}
    return identity.email.strip().lower() in wanted


def missing_analyst_accounts(
    emails: tuple[str, ...],
    *,
    admin: Any,
) -> tuple[str, ...]:
    """Return configured Analyst emails that have no auth account yet."""
    wanted = {email.strip().lower() for email in emails if email.strip()}
    if not wanted:
        return ()

    found: set[str] = set()
    seen: set[str] = set()
    page = 1
    while True:
        users = admin.list_users(page=page, per_page=200)
        new = [user for user in users if user.id not in seen]
        if not new:
            break
        for user in new:
            seen.add(user.id)
            found.add((user.email or "").strip().lower())
        page += 1
    return tuple(sorted(wanted - found))


def sync_reserved_analyst_emails(
    emails: tuple[str, ...],
    *,
    client: Any,
) -> None:
    """Replace the database copy of ANALYST_EMAILS used by the signup hook."""
    client.rpc(
        "sync_reserved_analyst_emails", {"p_emails": list(emails)}
    ).execute()
