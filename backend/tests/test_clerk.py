"""The Clerk boundary without a database (ADR 0001): session tokens, the JWKS cache and its
rotation, the Svix webhook signature and the Backend API client. Nothing here calls Clerk."""

import base64
import hashlib
import hmac
import json
import time

import clerk_fake
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from jwt.algorithms import RSAAlgorithm
from jwt.exceptions import PyJWKClientConnectionError

from app.auth import clerk

VERIFY = {"issuer": clerk_fake.ISSUER, "jwks_url": f"{clerk_fake.ISSUER}/.well-known/jwks.json", "authorized_parties": (clerk_fake.AUTHORIZED_PARTY,)}


@pytest.fixture(autouse=True)
def test_keys(monkeypatch):
    monkeypatch.setattr(clerk, "key_source_override", clerk_fake.Keys())


def verify(token: str) -> clerk.Claims:
    return clerk.verify_session_token(token, **VERIFY)


def test_the_frontend_api_host_comes_from_the_publishable_key():
    assert clerk.frontend_api_host(clerk_fake.PUBLISHABLE_KEY) == clerk_fake.HOST
    live = "pk_live_" + base64.b64encode(b"clerk.example.com$").decode()
    assert clerk.frontend_api_host(live) == "clerk.example.com"
    for invalid in ("", "sk_test_abc", "pk_test_", "pk_test_%%%", "pk_test_" + base64.b64encode(b"localhost$").decode(), "pk_test_" + base64.b64encode(b"\xff\xfe$").decode()):
        assert clerk.frontend_api_host(invalid) is None, invalid


def test_a_valid_token_gives_the_subject_session_and_factor_ages():
    subject = clerk_fake.new_id("user")
    assert verify(clerk_fake.session_token(subject, sts="active")).subject == subject
    claims = verify(clerk_fake.session_token(subject, session="sess_fictional0001", first_factor=3, second_factor=1))
    assert (claims.subject, claims.session_id, claims.first_factor_age, claims.second_factor_age) == (subject, "sess_fictional0001", 3, 1)
    assert claims.second_factor_verified and claims.first_factor_within(10) and not claims.first_factor_within(2)


def test_without_a_second_factor_or_factor_ages_nothing_is_assumed():
    subject = clerk_fake.new_id("user")
    assert not verify(clerk_fake.session_token(subject, second_factor=-1)).second_factor_verified
    bare = verify(clerk_fake.session_token(subject, drop=("fva",)))
    assert (bare.first_factor_age, bare.second_factor_age, bare.second_factor_verified, bare.first_factor_within(10)) == (None, None, False, False)
    odd = verify(clerk_fake.session_token(subject, first_factor=True, second_factor="0"))
    assert (odd.first_factor_age, odd.second_factor_age) == (None, None)


@pytest.mark.parametrize(("name", "claims"), [
    ("expired", {"lifetime": -10}),
    ("not yet valid", {"not_before": 60}),
    ("signed by another key", {"key": clerk_fake.OTHER_KEY}),
    ("unknown key id", {"kid": "ins_unknown"}),
    ("another issuer", {"issuer": "https://other-instance.clerk.accounts.dev"}),
    ("no authorized party", {"azp": None}),
    ("a foreign authorized party", {"azp": "https://attacker.example"}),
    ("no session", {"drop": ("sid",)}),
    ("no expiry", {"drop": ("exp",)}),
    ("no not-before", {"drop": ("nbf",)}),
    ("no issued-at", {"drop": ("iat",)}),
    ("a pending session (a Clerk task to finish)", {"sts": "pending"}),
])
def test_invalid_tokens_are_refused(name, claims):
    with pytest.raises(clerk.InvalidToken):
        verify(clerk_fake.session_token(clerk_fake.new_id("user"), **claims))


def test_a_few_seconds_of_clock_skew_are_tolerated():
    verify(clerk_fake.session_token(clerk_fake.new_id("user"), not_before=3))
    verify(clerk_fake.session_token(clerk_fake.new_id("user"), lifetime=-3))


@pytest.mark.parametrize("subject", ["admin", "user_", "user_short", "sess_abcdefghijkl", "user_abc/../def123"])
def test_unexpected_subjects_are_refused(subject):
    with pytest.raises(clerk.InvalidToken):
        verify(clerk_fake.session_token(subject))


def hs256(payload: dict, secret: bytes) -> str:
    """HS256 keyed with the public key, built by hand (PyJWT itself refuses PEM keys for HMAC)."""

    def segment(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    signing_input = segment(json.dumps({"alg": "HS256", "typ": "JWT", "kid": clerk_fake.KID}).encode()) + "." + segment(json.dumps(payload).encode())
    return signing_input + "." + segment(hmac.new(secret, signing_input.encode(), hashlib.sha256).digest())


def test_only_rs256_is_accepted():
    payload = jwt.decode(clerk_fake.session_token(clerk_fake.new_id("user")), options={"verify_signature": False})
    public_pem = clerk_fake.PRIVATE_KEY.public_key().public_bytes(encoding=Encoding.PEM, format=PublicFormat.SubjectPublicKeyInfo)
    forged = [
        jwt.encode(payload, None, algorithm="none", headers={"kid": clerk_fake.KID}),
        hs256(payload, public_pem),  # The classic algorithm confusion.
    ]
    for token in forged + ["not-a-token", "a.b.c", ""]:
        with pytest.raises(clerk.InvalidToken):
            verify(token)


def test_unreachable_keys_are_reported_as_unavailable(monkeypatch):
    monkeypatch.setattr(clerk, "key_source_override", clerk_fake.UnreachableKeys())
    with pytest.raises(clerk.ClerkUnavailable):
        verify(clerk_fake.session_token(clerk_fake.new_id("user")))


def jwk(private_key, kid: str) -> dict:
    return RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True) | {"kid": kid, "use": "sig", "alg": "RS256"}


def test_the_jwks_is_cached_and_fetched_again_when_clerk_rotates_its_key(monkeypatch):
    monkeypatch.setattr(clerk, "key_source_override", None)
    url = "https://rotation.clerk.accounts.dev/.well-known/jwks.json"
    published = {"keys": [jwk(clerk_fake.PRIVATE_KEY, "ins_first")]}
    fetches = []

    def fetch_data():
        fetches.append(time.monotonic())
        return published

    keys = clerk.key_source(url)
    keys.client.fetch_data = fetch_data
    arguments = VERIFY | {"jwks_url": url}
    subject = clerk_fake.new_id("user")
    first = clerk_fake.session_token(subject, kid="ins_first")
    clerk.verify_session_token(first, **arguments)
    clerk.verify_session_token(first, **arguments)
    assert len(fetches) == 1  # Cached.
    published = {"keys": [jwk(clerk_fake.PRIVATE_KEY, "ins_first"), jwk(clerk_fake.OTHER_KEY, "ins_second")]}
    rotated = clerk_fake.session_token(subject, kid="ins_second", key=clerk_fake.OTHER_KEY)
    assert clerk.verify_session_token(rotated, **arguments).subject == subject
    assert len(fetches) == 2  # The unknown key id made it fetch the set again, once.
    with pytest.raises(clerk.InvalidToken):
        clerk.verify_session_token(clerk_fake.session_token(subject, kid="ins_never_published"), **arguments)
    assert len(fetches) == 2  # Unknown key ids right after a fetch never make Clerk be asked again.


def test_unreachable_jwks_is_reported_as_unavailable(monkeypatch):
    monkeypatch.setattr(clerk, "key_source_override", None)
    url = "https://unreachable.clerk.accounts.dev/.well-known/jwks.json"

    def unreachable():
        raise PyJWKClientConnectionError("down")

    clerk.key_source(url).client.fetch_data = unreachable
    with pytest.raises(clerk.ClerkUnavailable):
        clerk.verify_session_token(clerk_fake.session_token(clerk_fake.new_id("user")), **VERIFY | {"jwks_url": url})


# Svix's published example (docs.svix.com, "Verifying payloads manually").
SVIX_SECRET = "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw"
SVIX_HEADERS = {"svix-id": "msg_p5jXN8AQM9LWM0D4loKWxJek", "svix-timestamp": "1614265330", "svix-signature": "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE="}
SVIX_BODY = b'{"test": 2432232314}'


def test_webhook_signatures_follow_svix():
    clerk.verify_webhook(SVIX_SECRET, SVIX_HEADERS, SVIX_BODY, now=1614265330)
    several = SVIX_HEADERS | {"svix-signature": "v1,bm90IHRoaXMgb25l v2,ignored " + SVIX_HEADERS["svix-signature"]}
    clerk.verify_webhook(SVIX_SECRET, several, SVIX_BODY, now=1614265330 + 299)


@pytest.mark.parametrize(("headers", "body", "now"), [
    (SVIX_HEADERS, b'{"test": 2432232315}', 1614265330),  # Body changed.
    (SVIX_HEADERS | {"svix-id": "msg_other"}, SVIX_BODY, 1614265330),  # Another delivery.
    (SVIX_HEADERS, SVIX_BODY, 1614265330 + 301),  # Too late (replay).
    (SVIX_HEADERS, SVIX_BODY, 1614265330 - 301),  # From the future.
    ({key: value for key, value in SVIX_HEADERS.items() if key != "svix-signature"}, SVIX_BODY, 1614265330),
    (SVIX_HEADERS | {"svix-timestamp": "yesterday"}, SVIX_BODY, 1614265330),
    (SVIX_HEADERS | {"svix-signature": "v2," + SVIX_HEADERS["svix-signature"][3:]}, SVIX_BODY, 1614265330),
])
def test_wrong_stale_or_unsigned_webhooks_are_refused(headers, body, now):
    with pytest.raises(clerk.InvalidWebhook):
        clerk.verify_webhook(SVIX_SECRET, headers, body, now=now)


def test_a_webhook_secret_must_be_valid():
    with pytest.raises(clerk.InvalidWebhook):
        clerk.verify_webhook("whsec_not base64!", SVIX_HEADERS, SVIX_BODY, now=1614265330)
    with pytest.raises(clerk.InvalidWebhook):
        clerk.verify_webhook("", SVIX_HEADERS, SVIX_BODY, now=1614265330)


def backend_api(monkeypatch, handler) -> clerk.ClerkAPI:
    api = clerk.ClerkAPI("https://api.clerk.example/v1", "sk_test_pytest-only")
    monkeypatch.setattr(api, "_client", lambda: httpx.Client(base_url=api.base_url, transport=httpx.MockTransport(handler)))
    return api


def user_body(email: str, status: str = "verified") -> dict:
    return {
        "id": "user_fictional0001", "primary_email_address_id": "idn_2",
        "email_addresses": [{"id": "idn_1", "email_address": "old@example.com", "verification": {"status": "verified"}}, {"id": "idn_2", "email_address": email, "verification": {"status": status}}],
    }


def test_the_backend_api_reads_the_primary_verified_address(monkeypatch):
    answers = {"/v1/users/user_known0001": httpx.Response(200, json=user_body("Primary@Example.com")), "/v1/users/user_unverified1": httpx.Response(200, json=user_body("new@example.com", "unverified"))}
    api = backend_api(monkeypatch, lambda request: answers.get(request.url.path, httpx.Response(404)))
    assert api.user("user_known0001") == clerk.ClerkUser("primary@example.com", True)
    assert api.user("user_unverified1") == clerk.ClerkUser("new@example.com", False)
    assert api.user("user_missing0001") is None
    assert clerk.primary_email({"email_addresses": []}) == clerk.ClerkUser(None, False)
    assert clerk.primary_email({"totp_enabled": True, "email_addresses": []}).totp_enabled is True
    assert clerk.primary_email({"two_factor_enabled": True, "backup_code_enabled": True}).totp_enabled is False


def test_backend_api_failures_are_reported_as_unavailable(monkeypatch):
    api = backend_api(monkeypatch, lambda request: httpx.Response(500))
    for call in (lambda: api.user("user_fictional0001"), lambda: api.delete_user("user_fictional0001"), lambda: api.existing(["user_fictional0001"])):
        with pytest.raises(clerk.ClerkUnavailable):
            call()

    def unreachable(request):
        raise httpx.ConnectError("down", request=request)

    api = backend_api(monkeypatch, unreachable)
    with pytest.raises(clerk.ClerkUnavailable):
        api.user("user_fictional0001")


def test_deleting_a_user_already_gone_counts_as_deleted(monkeypatch):
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(404)

    backend_api(monkeypatch, handler).delete_user("user_gone000001")
    assert calls == [("DELETE", "/v1/users/user_gone000001")]


def test_existing_users_are_asked_100_at_a_time(monkeypatch):
    asked = []

    def handler(request):
        ids = request.url.params.get_list("user_id")
        asked.append(len(ids))
        return httpx.Response(200, json=[{"id": value} for value in ids if not value.endswith("7")])

    ids = [f"user_fictional{index:04d}" for index in range(250)]
    found = backend_api(monkeypatch, handler).existing(ids)
    assert asked == [100, 100, 50]
    assert found == {value for value in ids if not value.endswith("7")}
