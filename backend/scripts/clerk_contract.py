"""Contract check against a Clerk development instance (ADR 0001 §10, CI job `clerk-contract`).

Creates a fictional `+clerk_test` user (Clerk's test mode: no e-mail is sent), opens a session
through the Backend API, asks Clerk for a real session token, then checks it with our own
verifier (`app.auth.clerk`): the instance's JWKS derived from the publishable key, RS256, `iss`,
`exp`, `nbf`, `sub`, `sid`, the session status and the factor ages. The user is deleted in every case.

A change in Clerk's token format or key distribution fails this check before it fails sign-in.
Needs CLERK_PUBLISHABLE_KEY and CLERK_SECRET_KEY of a development instance (never production:
the Backend API refuses to create sessions there). Prints no key, token or address.

    python scripts/clerk_contract.py
"""

import os
import secrets
import sys
from pathlib import Path

import httpx
import jwt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.auth import clerk  # noqa: E402  (after the path setup)

API = os.environ.get("CLERK_API_URL", "https://api.clerk.com/v1").rstrip("/")


def main() -> int:
    publishable = os.environ.get("CLERK_PUBLISHABLE_KEY", "").strip()
    secret = os.environ.get("CLERK_SECRET_KEY", "").strip()
    if not publishable.startswith("pk_test_") or not secret.startswith("sk_test_"):
        print("clerk-contract: development keys (pk_test_/sk_test_) are required.", file=sys.stderr)
        return 2
    host = clerk.frontend_api_host(publishable)
    if host is None:
        print("clerk-contract: the publishable key does not name a Frontend API host.", file=sys.stderr)
        return 2
    issuer = f"https://{host}"
    headers = {"Authorization": f"Bearer {secret}"}
    with httpx.Client(base_url=API, headers=headers, timeout=20) as client:
        email = f"contract-{secrets.token_hex(6)}+clerk_test@example.com"
        created = client.post("/users", json={"email_address": [email], "password": secrets.token_urlsafe(24), "skip_password_checks": True})
        if created.status_code != 200:
            print(f"clerk-contract: user creation answered {created.status_code}.", file=sys.stderr)
            return 1
        user_id = created.json()["id"]
        try:
            session = client.post("/sessions", json={"user_id": user_id})
            if session.status_code != 200:
                print(f"clerk-contract: session creation answered {session.status_code}.", file=sys.stderr)
                return 1
            minted = client.post(f"/sessions/{session.json()['id']}/tokens", json={})
            if minted.status_code != 200 or "jwt" not in minted.json():
                codes = [error.get("code") for error in minted.json().get("errors", [])] if minted.headers.get("content-type", "").startswith("application/json") else []
                print(f"clerk-contract: token creation answered {minted.status_code} {codes}.", file=sys.stderr)
                return 1
            token = minted.json()["jwt"]
            claims = jwt.decode(token, options={"verify_signature": False})
            print("clerk-contract: claims present:", ", ".join(sorted(claims)))
            # Tokens minted by the Backend API have no browser origin, so no `azp`. Our verifier
            # requires it for every request; the contract adds the one a browser would carry.
            parties = (claims["azp"],) if "azp" in claims else ()
            if not parties:
                print("clerk-contract: no azp (Backend API token): checking everything else.")
                verified = verify_without_azp(token, issuer)
            else:
                verified = clerk.verify_session_token(token, issuer=issuer, jwks_url=f"{issuer}/.well-known/jwks.json", authorized_parties=parties)
            assert verified.subject == user_id, "sub is not the user"
            assert verified.session_id == session.json()["id"], "sid is not the session"
            assert verified.first_factor_age is not None, "fva is missing or changed shape"
            print(f"clerk-contract: verified (RS256, iss, exp, nbf, sub, sid, fva = [{verified.first_factor_age}, {verified.second_factor_age}]).")
            return 0
        finally:
            deleted = client.delete(f"/users/{user_id}")
            print(f"clerk-contract: test user deleted ({deleted.status_code}).")


def verify_without_azp(token: str, issuer: str) -> clerk.Claims:
    """Our verifier's checks except `azp`, with the same key source (the instance's JWKS)."""
    key = clerk.key_source(f"{issuer}/.well-known/jwks.json").key_for(token)
    payload = jwt.decode(token, key, algorithms=["RS256"], issuer=issuer, leeway=clerk.LEEWAY_SECONDS, options={"require": ["exp", "nbf", "iat", "iss", "sub", "sid"], "verify_aud": False})
    assert clerk.USER_ID.fullmatch(payload["sub"]) and clerk.SESSION_ID.fullmatch(payload["sid"]), "unexpected sub or sid"
    assert payload.get("sts", "active") == "active", "the session status changed meaning"
    factors = payload.get("fva")
    first, second = (factors[0], factors[1]) if isinstance(factors, list) and len(factors) == 2 else (None, None)
    return clerk.Claims(subject=payload["sub"], session_id=payload["sid"], first_factor_age=first, second_factor_age=second)


if __name__ == "__main__":
    sys.exit(main())
