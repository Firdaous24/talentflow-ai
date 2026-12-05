"""Second factor for recruiters (phase 11, decision D11): enrollment, confirmation per session,
replay refusal, single-use recovery codes, rate limit, rotation and audit without secrets."""

import base64
import re

import pytest
from conftest import TEST_SECRET, new_v2_client
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from v2_helpers import MFA_SECRETS, PASSWORD, last_link, login, register, sign_up, totp, unsafe, verify

from app.auth import mfa
from app.db.models import MfaRecoveryCode, User

# RFC 6238, appendix B (SHA-1 seed "12345678901234567890"), last six digits of each value.
RFC_SECRET = base64.b32encode(b"12345678901234567890").decode("ascii")
RFC_VECTORS = [(59, "287082"), (1111111109, "081804"), (1111111111, "050471"), (1234567890, "005924"), (2000000000, "279037"), (20000000000, "353130")]


def db(url: str) -> Session:
    return Session(create_engine(url))


def detail(response) -> str:
    return response.json()["detail"]["code"]


def pending_recruiter(client, email: str = "mfa@example.com") -> dict:
    """A verified recruiter signed in with the password only (the second factor is not enrolled)."""
    assert register(client, email, "recruiter").status_code == 202
    assert verify(client, email).status_code == 200
    response = login(client, email, second_factor=False)
    assert response.status_code == 200, response.text
    return response.json()


# The time step of the code used at enrollment: later codes are computed from it, so a 30-second
# boundary crossed during a test never turns « the code already used » into a fresh one.
ENROLLED_STEP: dict[str, int] = {}


def enrolled_recruiter(client, email: str = "mfa@example.com") -> list[str]:
    """Enrolled, then signed out and back in with the password only: the session waits for a code."""
    pending_recruiter(client, email)
    secret = unsafe(client, "POST", "/api/v2/auth/mfa/setup").json()["secret"]
    MFA_SECRETS[email] = secret
    ENROLLED_STEP[email] = mfa.current_step()
    enabled = unsafe(client, "POST", "/api/v2/auth/mfa/enable", {"code": mfa.code_at(secret, ENROLLED_STEP[email])})
    assert enabled.status_code == 200, enabled.text
    assert unsafe(client, "POST", "/api/v2/auth/logout").status_code == 204
    assert login(client, email, second_factor=False).status_code == 200
    return enabled.json()["recovery_codes"]


@pytest.mark.parametrize(("moment", "code"), RFC_VECTORS)
def test_codes_follow_rfc_6238(moment, code):
    assert mfa.code_at(RFC_SECRET, mfa.current_step(moment)) == code


def test_codes_are_accepted_once_within_one_step_of_drift():
    secret = mfa.new_secret()
    now = 1_800_000_000.0
    step = mfa.current_step(now)
    for offset in (-1, 0, 1):
        assert mfa.matching_step(secret, mfa.code_at(secret, step + offset), None, now) == step + offset
    for offset in (-2, 2):
        assert mfa.matching_step(secret, mfa.code_at(secret, step + offset), None, now) is None
    # Replay: once a step was accepted, neither it nor an earlier one is accepted again.
    assert mfa.matching_step(secret, mfa.code_at(secret, step), step, now) is None
    assert mfa.matching_step(secret, mfa.code_at(secret, step - 1), step, now) is None
    assert mfa.matching_step(secret, mfa.code_at(secret, step + 1), step, now) == step + 1
    assert mfa.matching_step(secret, " " + mfa.code_at(secret, step)[:3] + " " + mfa.code_at(secret, step)[3:], None, now) == step
    assert mfa.matching_step(secret, "12345", None, now) is None and mfa.matching_step(secret, "abcdef", None, now) is None


def test_recovery_codes_are_random_and_only_hashed():
    codes = mfa.new_recovery_codes()
    assert len(codes) == len(set(codes)) == 10
    assert all(re.fullmatch(r"[a-z2-9]{5}-[a-z2-9]{5}", code) for code in codes)
    assert all(mfa.looks_like_recovery(code) and mfa.looks_like_recovery(code.upper()) for code in codes)
    key = TEST_SECRET.encode()
    assert mfa.recovery_hash(key, codes[0]) == mfa.recovery_hash(key, " " + codes[0].upper() + " ")
    assert mfa.recovery_hash(key, codes[0]) != mfa.recovery_hash(b"another key", codes[0])


def test_recruiters_enroll_on_first_sign_in_and_nothing_else_is_reachable_before(v2_client, v2_env):
    payload = pending_recruiter(v2_client)
    assert payload["account"]["mfa"] == {"required": True, "enabled": False, "verified": False}
    assert v2_client.get("/api/v2/auth/me").json()["mfa"] == {"required": True, "enabled": False, "verified": False}
    assert detail(v2_client.get("/api/v2/orgs")) == "mfa_required"
    assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/enable", {"code": "123456"})) == "mfa_setup_required"
    assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": "123456"})) == "mfa_setup_required"

    setup = unsafe(v2_client, "POST", "/api/v2/auth/mfa/setup")
    assert setup.status_code == 200, setup.text
    secret, uri = setup.json()["secret"], setup.json()["otpauth_uri"]
    assert re.fullmatch(r"[A-Z2-7]{32}", secret)
    assert uri.startswith("otpauth://totp/TalentFlow%20AI%3Amfa%40example.com?secret=" + secret)
    assert "issuer=TalentFlow%20AI" in uri and "digits=6" in uri and "period=30" in uri
    with db(v2_env) as session:
        sealed = session.scalar(select(User.mfa_secret_enc).where(User.email == "mfa@example.com"))
    assert sealed is not None and secret.encode() not in sealed  # Sealed, never stored in clear.
    assert v2_client.get("/api/v2/auth/me").json()["mfa"]["enabled"] is False  # Not on before a first code.

    wrong = unsafe(v2_client, "POST", "/api/v2/auth/mfa/enable", {"code": totp(secret, 3)})
    assert (wrong.status_code, detail(wrong)) == (400, "invalid_mfa_code")
    old_cookie = v2_client.cookies.get("__Host-tf_session")
    enabled = unsafe(v2_client, "POST", "/api/v2/auth/mfa/enable", {"code": totp(secret)})
    assert enabled.status_code == 200, enabled.text
    body = enabled.json()
    assert body["account"]["mfa"] == {"required": True, "enabled": True, "verified": True}
    assert len(body["recovery_codes"]) == 10 and body["csrf_token"]
    assert v2_client.cookies.get("__Host-tf_session") not in {None, old_cookie}  # Rotated.
    assert v2_client.get("/api/v2/orgs").status_code == 200
    assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/setup")) == "mfa_already_enabled"
    assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/enable", {"code": totp(secret, 1)})) == "mfa_already_enabled"
    with db(v2_env) as session:
        hashes = session.scalars(select(MfaRecoveryCode.code_hash)).all()
    assert len(hashes) == 10 and all(code.encode() not in b"".join(hashes) for code in body["recovery_codes"])


def test_the_previous_session_identifier_is_revoked_when_the_second_factor_is_confirmed(v2_client):
    pending_recruiter(v2_client)
    old_cookie = v2_client.cookies.get("__Host-tf_session")
    secret = unsafe(v2_client, "POST", "/api/v2/auth/mfa/setup").json()["secret"]
    assert unsafe(v2_client, "POST", "/api/v2/auth/mfa/enable", {"code": totp(secret)}).status_code == 200
    with new_v2_client() as stale:
        stale.cookies.set("__Host-tf_session", old_cookie)
        assert detail(stale.get("/api/v2/auth/me")) == "not_authenticated"


def test_each_sign_in_asks_for_a_new_code_and_a_code_is_never_accepted_twice(v2_client):
    enrolled_recruiter(v2_client)
    secret, step = MFA_SECRETS["mfa@example.com"], ENROLLED_STEP["mfa@example.com"]
    assert v2_client.get("/api/v2/auth/me").json()["mfa"] == {"required": True, "enabled": True, "verified": False}
    assert detail(v2_client.get("/api/v2/orgs")) == "mfa_required"
    assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/setup")) == "mfa_already_enabled"  # No silent re-enrollment.
    # The code used at enrollment is refused; the next step's code is accepted, once.
    assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": mfa.code_at(secret, step)})) == "invalid_mfa_code"
    verified = unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": mfa.code_at(secret, step + 1)})
    assert verified.status_code == 200, verified.text
    assert verified.json()["account"]["mfa"]["verified"] is True
    assert v2_client.get("/api/v2/orgs").status_code == 200
    assert unsafe(v2_client, "POST", "/api/v2/auth/logout").status_code == 204
    assert login(v2_client, "mfa@example.com", second_factor=False).status_code == 200
    assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": mfa.code_at(secret, step + 1)})) == "invalid_mfa_code"


def test_recovery_codes_work_once_each(v2_client, v2_env):
    codes = enrolled_recruiter(v2_client)
    first = unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": " " + codes[0].upper() + " "})
    assert first.status_code == 200, first.text
    assert unsafe(v2_client, "POST", "/api/v2/auth/logout").status_code == 204
    assert login(v2_client, "mfa@example.com", second_factor=False).status_code == 200
    assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": codes[0]})) == "invalid_mfa_code"
    assert unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": codes[1]}).status_code == 200
    with db(v2_env) as session:
        used = session.scalar(text("SELECT count(*) FROM mfa_recovery_codes WHERE used_at IS NOT NULL"))
    assert used == 2


def test_failed_codes_are_rate_limited_per_account(v2_client):
    enrolled_recruiter(v2_client)
    for _ in range(5):
        assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": "000000"})) in {"invalid_mfa_code"}
    locked = unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": totp(MFA_SECRETS["mfa@example.com"], 1)})
    assert (locked.status_code, detail(locked)) == (429, "too_many_attempts")
    assert int(locked.headers["Retry-After"]) > 0


def test_candidates_have_no_second_factor_to_confirm(v2_client):
    payload = sign_up(v2_client, "candidate@example.com", "candidate")
    assert payload["account"]["mfa"] == {"required": False, "enabled": False, "verified": False}
    assert v2_client.get("/api/v2/me/consents").status_code == 200
    assert detail(unsafe(v2_client, "POST", "/api/v2/auth/mfa/setup")) == "forbidden_role"


def test_deleting_an_enrolled_account_needs_the_second_factor_too(v2_client, v2_env):
    enrolled_recruiter(v2_client)
    refused = unsafe(v2_client, "DELETE", "/api/v2/me", {"password": PASSWORD})
    assert (refused.status_code, detail(refused)) == (403, "mfa_required")
    assert unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": totp(MFA_SECRETS["mfa@example.com"], 1)}).status_code == 200
    assert unsafe(v2_client, "DELETE", "/api/v2/me", {"password": PASSWORD}).status_code == 204
    with db(v2_env) as session:
        assert session.scalar(text("SELECT count(*) FROM mfa_recovery_codes")) == 0


def test_a_recruiter_who_never_enrolled_can_still_delete_the_account(v2_client, v2_env):
    pending_recruiter(v2_client)
    assert unsafe(v2_client, "DELETE", "/api/v2/me", {"password": PASSWORD}).status_code == 204
    with db(v2_env) as session:
        assert session.scalar(select(User).where(User.email == "mfa@example.com")) is None


def test_a_password_reset_keeps_the_second_factor(v2_client):
    enrolled_recruiter(v2_client)
    assert unsafe(v2_client, "POST", "/api/v2/auth/password/forgot", {"email": "mfa@example.com"}).status_code == 202
    token = last_link("mfa@example.com", "/reset-password")
    assert unsafe(v2_client, "POST", "/api/v2/auth/password/reset", {"token": token, "password": "a brand new password"}).status_code == 204
    again = login(v2_client, "mfa@example.com", "a brand new password", second_factor=False)
    assert again.json()["account"]["mfa"] == {"required": True, "enabled": True, "verified": False}
    assert detail(v2_client.get("/api/v2/orgs")) == "mfa_required"


def test_second_factor_events_are_audited_without_codes_or_secrets(v2_client, v2_env):
    codes = enrolled_recruiter(v2_client)
    secret = MFA_SECRETS["mfa@example.com"]
    unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": "000000"})
    assert unsafe(v2_client, "POST", "/api/v2/auth/mfa/verify", {"code": codes[2]}).status_code == 200
    with db(v2_env) as session:
        rows = session.execute(text("SELECT action, details FROM audit_log WHERE action LIKE 'auth.mfa%' ORDER BY id")).all()
    assert [(row.action, row.details) for row in rows] == [
        ("auth.mfa_setup", {}), ("auth.mfa_enabled", {}), ("auth.mfa_failed", {}), ("auth.mfa_verified", {"method": "recovery_code"}),
    ]
    dump = repr(rows)
    assert secret not in dump and all(code not in dump for code in codes)
