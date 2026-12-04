"""Time-based one-time passwords (RFC 6238: HMAC-SHA1, 6 digits, 30-second steps), with the
standard library only, and single-use recovery codes (phase 11, decision D11).

- A code is accepted for the current step or one step before or after (clock drift), and
  only for a step later than the last accepted one: a code is never accepted twice.
- Recovery codes are random, shown once, and stored as keyed hashes only.
"""

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from urllib.parse import quote

PERIOD = 30
DIGITS = 6
WINDOW = 1
ISSUER = "TalentFlow AI"
RECOVERY_CODES = 10
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def new_secret() -> str:
    """160 random bits in base32 (no padding), as authenticator applications expect."""
    return base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")


def _key(secret: str) -> bytes:
    return base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // PERIOD)


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(_key(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def matching_step(secret: str, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """The step a code belongs to, within the drift window and later than the last accepted
    step; None when the code is wrong, expired or already used."""
    code = code.strip().replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    step = current_step(now)
    for candidate in range(step - WINDOW, step + WINDOW + 1):
        if last_step is not None and candidate <= last_step:
            continue
        if hmac.compare_digest(code_at(secret, candidate), code):
            return candidate
    return None


def otpauth_uri(secret: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}", safe="")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER, safe='')}&algorithm=SHA1&digits={DIGITS}&period={PERIOD}"


def new_recovery_codes(count: int = RECOVERY_CODES) -> list[str]:
    return ["-".join("".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(5)) for _ in range(2)) for _ in range(count)]


def normalize_recovery(code: str) -> str:
    return code.strip().lower().replace(" ", "")


def recovery_hash(secret_key: bytes, code: str) -> bytes:
    return hmac.new(secret_key, b"mfa-recovery|" + normalize_recovery(code).encode("utf-8"), hashlib.sha256).digest()


def looks_like_recovery(code: str) -> bool:
    return "-" in code and len(normalize_recovery(code)) == 11
