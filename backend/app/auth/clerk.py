"""Identity with Clerk (docs/adr/0001-clerk-identity.md).

Clerk handles identity: sign-up, sign-in, e-mail verification, sessions and the second factor.
This backend keeps authorization (roles, organizations, RLS, audit, consents, anonymity,
retention and erasure). This module is the whole boundary between the two:

- `verify_session_token`: a session token is checked locally. Its RS256 signature is checked
  with the instance's JWKS, derived from the publishable key, cached and refreshed when Clerk
  rotates its key. Then `iss`, `azp` (the authorized frontend origins: Clerk session tokens
  carry no `aud`), `exp`, `nbf`, `sub`, `sid` and the session status (`sts`);
- `ClerkAPI`: the Backend API calls the backend needs (read a user's verified e-mail and
  whether an authenticator app is enrolled, delete a user, list which linked users still exist);
- `verify_webhook`: the Svix signature of a webhook, on the raw body, with a 5-minute window.

No token, key, e-mail or webhook body is ever logged.
"""

import base64
import binascii
import hashlib
import hmac
import re
import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Protocol

import httpx
import jwt
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError

LEEWAY_SECONDS = 5
WEBHOOK_TOLERANCE_SECONDS = 300
JWKS_CACHE_SECONDS = 3600
USER_ID = re.compile(r"user_[A-Za-z0-9]{8,64}")
SESSION_ID = re.compile(r"sess_[A-Za-z0-9]{8,64}")
HOST = re.compile(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}")


class InvalidToken(Exception):
    """The session token is missing, malformed, expired, not yet valid or wrongly signed."""


class ClerkUnavailable(Exception):
    """Clerk could not be reached (JWKS or Backend API)."""


class InvalidWebhook(Exception):
    """The webhook is unsigned, wrongly signed or outside the time window."""


def frontend_api_host(publishable_key: str) -> str | None:
    """The instance's Frontend API host, encoded in the publishable key (pk_<env>_<base64 of "host$">)."""
    match = re.fullmatch(r"pk_(?:test|live)_([A-Za-z0-9+/=_-]+)", publishable_key or "")
    if not match:
        return None
    encoded = match[1] + "=" * (-len(match[1]) % 4)
    try:
        host = base64.b64decode(encoded, validate=False).decode("ascii").rstrip("$")
    except (binascii.Error, UnicodeDecodeError):
        return None
    return host if HOST.fullmatch(host) else None


@dataclass(frozen=True)
class Claims:
    subject: str
    session_id: str
    # `fva`: minutes since the first and the second factor were verified in this session (-1: never).
    first_factor_age: int | None
    second_factor_age: int | None

    @property
    def second_factor_verified(self) -> bool:
        return self.second_factor_age is not None and self.second_factor_age >= 0

    def first_factor_within(self, minutes: int) -> bool:
        return self.first_factor_age is not None and 0 <= self.first_factor_age <= minutes


class KeySource(Protocol):
    def key_for(self, token: str) -> object: ...


class JwksKeys:
    """The instance's public keys, fetched from its Frontend API and cached. An unknown key id
    (Clerk rotated its key) makes PyJWKClient fetch the set again once."""

    def __init__(self, url: str) -> None:
        self.client = PyJWKClient(url, cache_keys=True, max_cached_keys=16, cache_jwk_set=True, lifespan=JWKS_CACHE_SECONDS, timeout=5)

    def key_for(self, token: str) -> object:
        try:
            return self.client.get_signing_key_from_jwt(token).key
        except PyJWKClientConnectionError as error:
            raise ClerkUnavailable("The identity provider's keys could not be fetched.") from error
        except (PyJWKClientError, jwt.DecodeError) as error:
            raise InvalidToken("Unknown signing key.") from error


_sources: dict[str, KeySource] = {}
_sources_lock = threading.Lock()
# Tests (and nothing else) replace the key source; production always uses the JWKS.
key_source_override: KeySource | None = None


def key_source(jwks_url: str) -> KeySource:
    if key_source_override is not None:
        return key_source_override
    with _sources_lock:
        if jwks_url not in _sources:
            _sources[jwks_url] = JwksKeys(jwks_url)
        return _sources[jwks_url]


def _age(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def verify_session_token(token: str, *, issuer: str, jwks_url: str, authorized_parties: Iterable[str]) -> Claims:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.DecodeError as error:
        raise InvalidToken("Malformed token.") from error
    if header.get("alg") != "RS256":
        raise InvalidToken("Unexpected signing algorithm.")
    key = key_source(jwks_url).key_for(token)
    try:
        payload = jwt.decode(
            token, key, algorithms=["RS256"], issuer=issuer, leeway=LEEWAY_SECONDS,
            options={"require": ["exp", "nbf", "iat", "iss", "sub", "sid", "azp"], "verify_aud": False},
        )
    except jwt.PyJWTError as error:
        raise InvalidToken("Invalid token.") from error
    if payload["azp"] not in set(authorized_parties):
        raise InvalidToken("Unauthorized party.")
    if not USER_ID.fullmatch(str(payload["sub"])) or not SESSION_ID.fullmatch(str(payload["sid"])):
        raise InvalidToken("Unexpected subject or session.")
    # Session token v2: a "pending" session still has a Clerk task to finish (e.g. a new password);
    # like Clerk's own SDKs, it counts as signed out until then.
    if payload.get("sts", "active") != "active":
        raise InvalidToken("The session is not active yet.")
    factors = payload.get("fva")
    first, second = (factors[0], factors[1]) if isinstance(factors, list) and len(factors) == 2 else (None, None)
    return Claims(subject=payload["sub"], session_id=payload["sid"], first_factor_age=_age(first), second_factor_age=_age(second))


@dataclass(frozen=True)
class ClerkUser:
    email: str | None
    email_verified: bool
    # An authenticator app (TOTP) is enrolled; backup codes alone do not count.
    totp_enabled: bool = False


class ClerkAPI:
    """Clerk's Backend API, with the secret key. Only these calls are made."""

    def __init__(self, base_url: str, secret_key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.secret_key = secret_key

    def _client(self) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, headers={"Authorization": f"Bearer {self.secret_key}"}, timeout=10, follow_redirects=False)

    def user(self, user_id: str) -> ClerkUser | None:
        """The user's primary e-mail address and whether Clerk verified it (None: no such user)."""
        try:
            with self._client() as client:
                response = client.get(f"/users/{user_id}")
        except httpx.HTTPError as error:
            raise ClerkUnavailable("The identity provider could not be reached.") from error
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise ClerkUnavailable(f"Unexpected identity provider answer ({response.status_code}).")
        return primary_email(response.json())

    def delete_user(self, user_id: str) -> None:
        """Deletes the user in Clerk; a user already gone counts as deleted."""
        try:
            with self._client() as client:
                response = client.delete(f"/users/{user_id}")
        except httpx.HTTPError as error:
            raise ClerkUnavailable("The identity provider could not be reached.") from error
        if response.status_code not in {200, 404}:
            raise ClerkUnavailable(f"Unexpected identity provider answer ({response.status_code}).")

    def existing(self, user_ids: list[str]) -> set[str]:
        """Which of these users still exist in Clerk (100 at a time)."""
        found: set[str] = set()
        try:
            with self._client() as client:
                for start in range(0, len(user_ids), 100):
                    batch = user_ids[start:start + 100]
                    response = client.get("/users", params=[("user_id", value) for value in batch] + [("limit", "100")])
                    if response.status_code != 200:
                        raise ClerkUnavailable(f"Unexpected identity provider answer ({response.status_code}).")
                    found.update(str(item.get("id")) for item in response.json() if isinstance(item, dict))
        except httpx.HTTPError as error:
            raise ClerkUnavailable("The identity provider could not be reached.") from error
        return found


def primary_email(user: Mapping) -> ClerkUser:
    """The primary address of a Clerk user object (Backend API or webhook payload)."""
    primary = user.get("primary_email_address_id")
    totp = user.get("totp_enabled") is True
    for address in user.get("email_addresses") or []:
        if address.get("id") == primary:
            verification = address.get("verification") or {}
            return ClerkUser(email=str(address.get("email_address") or "").lower() or None, email_verified=verification.get("status") == "verified", totp_enabled=totp)
    return ClerkUser(email=None, email_verified=False, totp_enabled=totp)


def verify_webhook(secret: str, headers: Mapping[str, str], body: bytes, now: float | None = None) -> None:
    """Svix signature (the scheme Clerk uses): HMAC-SHA256 of "<id>.<timestamp>.<body>" with the
    base64 key after "whsec_", any of the space-separated "v1,<base64>" signatures matching."""
    message_id, timestamp, signatures = headers.get("svix-id"), headers.get("svix-timestamp"), headers.get("svix-signature")
    if not (message_id and timestamp and signatures and secret):
        raise InvalidWebhook("Missing signature headers.")
    try:
        sent = int(timestamp)
        key = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
    except (ValueError, binascii.Error) as error:
        raise InvalidWebhook("Malformed signature headers.") from error
    if abs((time.time() if now is None else now) - sent) > WEBHOOK_TOLERANCE_SECONDS:
        raise InvalidWebhook("Outside the time window.")
    expected = base64.b64encode(hmac.new(key, f"{message_id}.{sent}.".encode() + body, hashlib.sha256).digest()).decode("ascii")
    for candidate in signatures.split():
        version, _, value = candidate.partition(",")
        if version == "v1" and hmac.compare_digest(value, expected):
            return
    raise InvalidWebhook("No matching signature.")
