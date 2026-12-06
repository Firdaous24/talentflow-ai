"""A stand-in for Clerk in tests (ADR 0001 §10): nothing here calls Clerk.

- an RSA key pair made for this test run signs session tokens, and `Keys` hands its public
  key to the verifier in place of the instance's JWKS;
- `FakeClerk` answers the three Backend API calls from memory, and can be made unreachable;
- `signed_webhook` signs an event the way Svix does, with a test-only secret.

Every address is fictional (`example.com`).
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass, field

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.auth import clerk

HOST = "fictional-instance.clerk.accounts.dev"
PUBLISHABLE_KEY = "pk_test_" + base64.b64encode(f"{HOST}$".encode()).decode().rstrip("=")
ISSUER = f"https://{HOST}"
AUTHORIZED_PARTY = "https://localhost"
WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"pytest-only-webhook-signing-key!").decode()
KID = "ins_test_key_1"
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Keys:
    """The verifier's key source: one known key id, as a JWKS would publish it."""

    def key_for(self, token: str) -> object:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
        except jwt.DecodeError as error:
            raise clerk.InvalidToken("Malformed token.") from error
        if kid != KID:
            raise clerk.InvalidToken("Unknown signing key.")
        return PRIVATE_KEY.public_key()


class UnreachableKeys:
    def key_for(self, token: str) -> object:
        raise clerk.ClerkUnavailable("The identity provider's keys could not be fetched.")


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"


def session_token(
    subject: str, *, session: str | None = None, first_factor: int | None = 0, second_factor: int | None = -1,
    lifetime: int = 3600, not_before: int = 0, issuer: str = ISSUER, azp: str | None = AUTHORIZED_PARTY,
    key=PRIVATE_KEY, algorithm: str = "RS256", kid: str = KID, drop: tuple[str, ...] = (), **extra: object,
) -> str:
    """A session token shaped like Clerk's (v2): `fva` holds the minutes since each factor."""
    now = int(time.time())
    payload: dict[str, object] = {
        "iss": issuer, "sub": subject, "sid": session or new_id("sess"), "azp": azp,
        "iat": now, "nbf": now + not_before, "exp": now + lifetime, "v": 2, "fva": [first_factor, second_factor], **extra,
    }
    for name in drop:
        payload.pop(name, None)
    if azp is None:
        payload.pop("azp")
    return jwt.encode(payload, key, algorithm=algorithm, headers={"kid": kid})


@dataclass
class FakeUser:
    email: str
    verified: bool = True
    totp: bool = False  # An authenticator app enrolled (recruiters, decision D11).


@dataclass
class FakeClerk:
    """Clerk's Backend API as the backend uses it, in memory."""

    users: dict[str, FakeUser] = field(default_factory=dict)
    deleted: list[str] = field(default_factory=list)
    unavailable: bool = False

    def add(self, email: str, verified: bool = True, totp: bool = False) -> str:
        user_id = new_id("user")
        self.users[user_id] = FakeUser(email, verified, totp)
        return user_id

    def by_email(self, email: str) -> str:
        return next(user_id for user_id, user in self.users.items() if user.email.lower() == email.lower())

    def _check(self) -> None:
        if self.unavailable:
            raise clerk.ClerkUnavailable("The identity provider could not be reached.")

    def user(self, user_id: str) -> clerk.ClerkUser | None:
        self._check()
        user = self.users.get(user_id)
        return clerk.ClerkUser(email=user.email.lower(), email_verified=user.verified, totp_enabled=user.totp) if user else None

    def delete_user(self, user_id: str) -> None:
        self._check()
        self.users.pop(user_id, None)
        self.deleted.append(user_id)

    def existing(self, user_ids: list[str]) -> set[str]:
        self._check()
        return {user_id for user_id in user_ids if user_id in self.users}


# The instance the helpers use; `conftest.v2_env` gives each test a new one.
CLERK = FakeClerk()


def user_event(kind: str, user_id: str, email: str | None = None, verified: bool = True) -> dict:
    data: dict[str, object] = {"id": user_id, "object": "user"}
    if email is not None:
        data |= {
            "primary_email_address_id": "idn_primary",
            "email_addresses": [{"id": "idn_primary", "email_address": email, "verification": {"status": "verified" if verified else "unverified"}}],
        }
    if kind == "user.deleted":
        data["deleted"] = True
    return {"type": kind, "object": "event", "data": data}


def signed_webhook(event: dict, *, delivery: str | None = None, secret: str = WEBHOOK_SECRET, sent: int | None = None) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(event).encode()
    delivery = delivery or new_id("msg")
    sent = int(time.time()) if sent is None else sent
    key = base64.b64decode(secret.removeprefix("whsec_"))
    signature = base64.b64encode(hmac.new(key, f"{delivery}.{sent}.".encode() + body, hashlib.sha256).digest()).decode()
    return body, {"svix-id": delivery, "svix-timestamp": str(sent), "svix-signature": f"v1,{signature}", "Content-Type": "application/json"}
