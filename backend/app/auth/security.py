"""Random tokens and pseudonymous references.

- Claim-link tokens are 256-bit random values; only their SHA-256 is stored.
- Audit actors are keyed pseudonyms, not reversible without the server secret.

Passwords, sessions and CSRF tokens are gone with Clerk (ADR 0001).
"""

import hashlib
import hmac
import secrets

TOKEN_BYTES = 32


def new_token() -> tuple[str, bytes]:
    """A URL-safe random token for the client and the digest to store."""
    token = secrets.token_urlsafe(TOKEN_BYTES)
    return token, hash_token(token)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def pseudonym(secret: bytes, value: object) -> str:
    """Stable keyed reference for the audit log: not reversible without the server secret."""
    return hmac.new(secret, f"actor|{value}".encode(), hashlib.sha256).hexdigest()
