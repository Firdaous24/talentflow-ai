"""Unit tests for /api/v2 building blocks that need no database."""

import re
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import ratelimit
from app.auth.ratelimit import RateLimiter, Rule
from app.auth.security import hash_token, new_token, pseudonym
from app.core.config import ConfigurationError, database_url, get_settings
from app.db.models import uuid7
from app.main import app

SECRET = b"unit-test-secret-0123456789abcdefghij"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def unconfigured(monkeypatch: pytest.MonkeyPatch):
    for name in ("DATABASE_URL", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "TALENTFLOW_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def configured_without_database(monkeypatch: pytest.MonkeyPatch):
    """Valid settings pointing at an unreachable database: enough for checks that run before any query."""
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://nobody:nothing@127.0.0.1:9/none")
    monkeypatch.setenv("TALENTFLOW_SECRET_KEY", SECRET.decode())
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_tokens_are_random_and_only_their_digest_is_stored():
    first, first_digest = new_token()
    second, _ = new_token()
    assert first != second and len(first) >= 43
    assert first_digest == hash_token(first) and len(first_digest) == 32
    assert first.encode() not in first_digest


def test_pseudonym_is_stable_keyed_and_not_the_identifier():
    user_id = uuid.uuid4()
    assert pseudonym(SECRET, user_id) == pseudonym(SECRET, user_id)
    assert pseudonym(SECRET, user_id) != pseudonym(b"another-secret-0123456789abcdefghijk", user_id)
    assert str(user_id) not in pseudonym(SECRET, user_id)


def test_rate_limiter_blocks_within_window_and_recovers():
    clock = FakeClock()
    limiter = RateLimiter(clock)
    rules = (Rule(2, 60), Rule(3, 3600))
    assert limiter.retry_after("login", "a@example.com", rules) == 0
    limiter.hit("login", "a@example.com")
    limiter.hit("login", "a@example.com")
    assert limiter.retry_after("login", "a@example.com", rules) == 60
    assert limiter.retry_after("login", "b@example.com", rules) == 0
    clock.now += 61
    assert limiter.retry_after("login", "a@example.com", rules) == 0
    limiter.hit("login", "a@example.com")
    # Third hit within the hour: the hourly rule now applies.
    assert limiter.retry_after("login", "a@example.com", rules) == 3600 - 61
    limiter.reset("login", "a@example.com")
    assert limiter.retry_after("login", "a@example.com", rules) == 0


def test_rate_limiter_keeps_no_raw_subject():
    limiter = RateLimiter(FakeClock())
    limiter.hit("login", "private@example.com")
    assert all("private@example.com" not in key for key in limiter._hits)


def test_rate_limit_defaults_are_the_documented_policies():
    # Sign-in, sign-up and second-factor attempts are limited by Clerk (ADR 0001).
    assert ratelimit.ONBOARDINGS_PER_CLIENT == (Rule(10, 3600),)
    for removed in ("REGISTRATIONS_PER_CLIENT", "LOGIN_FAILURES_PER_ACCOUNT", "LOGIN_ATTEMPTS_PER_CLIENT", "EMAILS_PER_ACCOUNT", "MFA_FAILURES_PER_ACCOUNT"):
        assert not hasattr(ratelimit, removed), removed
    assert ratelimit.CV_UPLOADS_PER_ACCOUNT == (Rule(20, 60), Rule(100, 86400))
    assert ratelimit.JOB_ANALYSES_PER_ACCOUNT == (Rule(30, 60), Rule(300, 86400))
    assert ratelimit.IMPORT_BATCHES_PER_ORGANIZATION == (Rule(3, 3600),)


def test_rate_limits_can_be_configured_from_the_environment(monkeypatch):
    default = (Rule(10, 3600),)
    monkeypatch.delenv("RATE_LIMIT_SAMPLE", raising=False)
    assert ratelimit.configured("SAMPLE", default) == default
    monkeypatch.setenv("RATE_LIMIT_SAMPLE", "  ")
    assert ratelimit.configured("SAMPLE", default) == default
    monkeypatch.setenv("RATE_LIMIT_SAMPLE", "200/3600")
    assert ratelimit.configured("SAMPLE", default) == (Rule(200, 3600),)
    monkeypatch.setenv("RATE_LIMIT_SAMPLE", "5/60, 20/3600")
    assert ratelimit.configured("SAMPLE", default) == (Rule(5, 60), Rule(20, 3600))
    for invalid in ("200", "0/60", "-1/60", "5/0", "five/60", "5/60,", "5/99999999", "5/60;20/3600"):
        monkeypatch.setenv("RATE_LIMIT_SAMPLE", invalid)
        with pytest.raises(ConfigurationError):
            ratelimit.configured("SAMPLE", default)


def test_higher_rate_limits_exist_only_in_the_e2e_compose_override():
    root = Path(__file__).resolve().parents[2]
    files = {name: root / name for name in ("docker-compose.yml", "compose.dev.yaml", "compose.test.yaml", "compose.e2e.yaml")}
    if not all(path.is_file() for path in files.values()):
        pytest.skip("Compose files are not part of the backend image")
    for name in ("docker-compose.yml", "compose.dev.yaml", "compose.test.yaml"):
        assert "RATE_LIMIT_" not in files[name].read_text(encoding="utf-8"), name
    override = files["compose.e2e.yaml"].read_text(encoding="utf-8")
    values = dict(re.findall(r"RATE_LIMIT_([A-Z_]+):\s*\"([^\"]+)\"", override))
    assert set(values) == {"ONBOARDINGS_PER_CLIENT"}
    for name, value in values.items():
        rules = [Rule(int(limit), float(window)) for limit, window in (part.split("/") for part in value.split(","))]
        defaults = getattr(ratelimit, name)
        assert all(rule.limit > default.limit for rule, default in zip(rules, defaults, strict=True)), name


def test_uuid7_is_versioned_and_time_ordered():
    values = [uuid7() for _ in range(50)]
    assert all(value.version == 7 and value.variant == uuid.RFC_4122 for value in values)
    assert [value.int >> 80 for value in values] == sorted(value.int >> 80 for value in values)


@pytest.mark.parametrize("secret", ["", "short-secret", "change-me-but-long-enough-0123456789abcdef"])
def test_settings_refuse_missing_short_or_placeholder_secret(monkeypatch, unconfigured, secret):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@db/name")
    monkeypatch.setenv("TALENTFLOW_SECRET_KEY", secret)
    with pytest.raises(ConfigurationError):
        get_settings()


def test_database_url_requires_postgresql_and_escapes_assembled_passwords(monkeypatch, unconfigured):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///local.db")
    with pytest.raises(ConfigurationError):
        database_url()
    monkeypatch.delenv("DATABASE_URL")
    with pytest.raises(ConfigurationError):
        database_url()
    monkeypatch.setenv("POSTGRES_USER", "app")
    monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss:w/rd#1")
    monkeypatch.setenv("POSTGRES_DB", "talentflow")
    url = database_url()
    assert (url.drivername, url.host, url.password, url.database) == ("postgresql+psycopg", "db", "p@ss:w/rd#1", "talentflow")


def test_unconfigured_account_api_answers_503_while_the_demo_api_keeps_working(unconfigured):
    with TestClient(app, base_url="http://localhost") as client:
        assert client.get("/api/v1/health").json() == {"status": "ok"}
        response = client.get("/api/v2/me/account")
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "service_not_configured"


def test_without_clerk_settings_the_account_api_answers_503_before_any_query(configured_without_database, monkeypatch):
    for name in ("CLERK_PUBLISHABLE_KEY", "VITE_CLERK_PUBLISHABLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(app, base_url="https://localhost") as client:
        response = client.get("/api/v2/me/account", headers={"Authorization": "Bearer anything"})
        assert (response.status_code, response.json()["detail"]["code"]) == (503, "service_not_configured")


def test_no_cookie_is_ever_set_and_unsafe_methods_are_unauthenticated_without_a_token(configured_without_database, monkeypatch):
    """ADR 0001: the credential is a bearer token, never a cookie, so there is no CSRF token any
    more. A state-changing request without a token is unauthenticated (401), before any query."""
    import clerk_fake

    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", clerk_fake.PUBLISHABLE_KEY)
    get_settings.cache_clear()
    with TestClient(app, base_url="https://localhost") as client:
        for method, path in [("POST", "/api/v2/onboarding"), ("DELETE", "/api/v2/me"), ("PUT", "/api/v2/me/consents/marketing"), ("PATCH", "/api/v2/me"), ("GET", "/api/v2/me/account")]:
            response = client.request(method, path, json={}, cookies={"__session": "a-cookie-is-never-a-credential"})
            assert (response.status_code, response.json()["detail"]["code"]) == (401, "not_authenticated"), (method, path)
            assert "set-cookie" not in response.headers
            for header, value in {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "no-referrer", "cache-control": "no-store"}.items():
                assert response.headers[header] == value


def test_api_responses_forbid_any_content_from_loading_or_running(configured_without_database):
    """Phase 11: an API response is never a document (deny-all CSP), on the platform and the demo alike."""
    with TestClient(app, base_url="https://localhost") as client:
        for path in ("/api/v2/me/account", "/api/v1/health"):
            response = client.get(path)
            assert response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'", path
            assert response.headers["x-content-type-options"] == "nosniff", path


def test_account_api_keeps_the_local_host_boundary(configured_without_database):
    with TestClient(app, base_url="https://localhost") as client:
        response = client.get("/api/v2/me/account", headers={"Host": "attacker.example"})
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "local_requests_only"
        response = client.get("/api/v2/me/account", headers={"Origin": "https://attacker.example"})
        assert response.status_code == 403


def test_account_api_bounds_json_bodies(configured_without_database):
    with TestClient(app, base_url="https://localhost") as client:
        response = client.post("/api/v2/onboarding", content=b"{" + b" " * (1024 * 1024 + 1), headers={"Content-Type": "application/json"})
        assert response.status_code == 413
