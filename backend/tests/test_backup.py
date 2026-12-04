"""Encrypted backups (phase 11): the stream format, then a real restore drill.

The drill dumps the test database with `pg_dump`, encrypts and decrypts the dump, restores it
into a new database and opens every CV version there with its data key. It needs the
PostgreSQL client tools of the server's major version: on PATH (CI installs them), or through
a command prefix, e.g. `BACKUP_TEST_PG_TOOLS="docker exec -i tf-test-pg"` with
`BACKUP_TEST_PG_URL=postgresql://talentflow_test:test-only-local@localhost:5432` (as seen
from inside that container). Without them the drill is skipped, unless REQUIRE_BACKUP_TESTS=1.
"""

import io
import os
import shlex
import shutil
import subprocess

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.backup import HEADER, BackupError, decrypt, encrypt, parse_key, verify

KEY = bytes(range(32))


def roundtrip(data: bytes, chunk_size: int = 64) -> bytes:
    sealed = io.BytesIO()
    encrypt(io.BytesIO(data), sealed, KEY, chunk_size)
    opened = io.BytesIO()
    decrypt(io.BytesIO(sealed.getvalue()), opened, KEY)
    return opened.getvalue()


def sealed(data: bytes, chunk_size: int = 64) -> bytes:
    out = io.BytesIO()
    encrypt(io.BytesIO(data), out, KEY, chunk_size)
    return out.getvalue()


def opens(blob: bytes, key: bytes = KEY) -> bytes:
    out = io.BytesIO()
    decrypt(io.BytesIO(blob), out, key)
    return out.getvalue()


@pytest.mark.parametrize("size", [0, 1, 63, 64, 65, 640, 1000])
def test_any_length_round_trips(size):
    data = os.urandom(size)
    assert roundtrip(data) == data


def test_the_same_dump_never_encrypts_twice_the_same_way():
    data = b"pg_dump output" * 50
    first, second = sealed(data), sealed(data)
    assert first != second and data not in first


def test_a_wrong_key_opens_nothing():
    with pytest.raises(BackupError, match="does not open"):
        opens(sealed(b"x" * 200), key=bytes(32))


@pytest.mark.parametrize("position", ["header", "first_chunk", "last_byte"])
def test_any_modified_byte_is_detected(position):
    blob = bytearray(sealed(b"y" * 300))
    index = {"header": 10, "first_chunk": HEADER.size + 10, "last_byte": len(blob) - 1}[position]
    blob[index] ^= 0x01
    with pytest.raises(BackupError):
        opens(bytes(blob))


def chunks_of(blob: bytes) -> tuple[bytes, list[bytes]]:
    header, rest, parts = blob[:HEADER.size], blob[HEADER.size:], []
    while rest:
        length = int.from_bytes(rest[:4], "big")
        parts.append(rest[:4 + length])
        rest = rest[4 + length:]
    return header, parts


def test_truncated_reordered_or_extended_backups_are_refused():
    header, parts = chunks_of(sealed(b"z" * 300))
    assert len(parts) == 5
    with pytest.raises(BackupError, match="truncated"):
        opens(header + b"".join(parts[:-1]))  # The final chunk is missing.
    with pytest.raises(BackupError):
        opens(header + parts[1] + parts[0] + b"".join(parts[2:]))  # Reordered.
    with pytest.raises(BackupError, match="after its final chunk"):
        opens(header + b"".join(parts) + parts[-1])  # Extended.
    with pytest.raises(BackupError, match="Not a TalentFlow backup"):
        opens(b"PGDMP" + b"\x00" * 40)


def test_the_backup_key_is_validated():
    for value in ("", "change-me-backup-key", "not base64 !", "c2hvcnQ"):
        with pytest.raises(BackupError):
            parse_key(value)
    assert parse_key("AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8") == KEY


# --- Restore drill against PostgreSQL -------------------------------------------------


def pg_tools() -> list[str] | None:
    prefix = os.environ.get("BACKUP_TEST_PG_TOOLS", "").strip()
    if prefix:
        return shlex.split(prefix)
    return [] if shutil.which("pg_dump") and shutil.which("pg_restore") else None


def tool_url(database: str) -> str:
    """The libpq URL of `database`, as the client tools reach the server."""
    base = os.environ.get("BACKUP_TEST_PG_URL", "").strip()
    if base:
        return f"{base.rstrip('/')}/{database}"
    url = make_url(os.environ["TEST_DATABASE_URL"]).set(drivername="postgresql", database=database)
    return url.render_as_string(hide_password=False)


def run(command: list[str], stdin: bytes | None = None) -> bytes:
    completed = subprocess.run(command, input=stdin, capture_output=True, check=False, timeout=300)
    assert completed.returncode == 0, completed.stderr.decode("utf-8", "replace")[-2000:]
    return completed.stdout


def test_an_encrypted_backup_restores_with_every_cv_readable(v2_client, v2_env):
    tools = pg_tools()
    if tools is None:
        if os.environ.get("REQUIRE_BACKUP_TESTS") == "1":
            pytest.fail("pg_dump and pg_restore are required when REQUIRE_BACKUP_TESTS=1.")
        pytest.skip("PostgreSQL client tools not available (set BACKUP_TEST_PG_TOOLS).")
    from conftest import SYNTHETIC_CVS, new_v2_client
    from v2_helpers import recruiter_job, registered_candidate

    from app.storage.crypto import DecryptionFailed, master_key

    registered_candidate(v2_client, 1, ["Python", "Docker"])
    with new_v2_client() as recruiter:
        recruiter_job(recruiter, "recruiter@example.com", "Backup Org")
    source = make_url(v2_env)
    restored = f"{source.database}_restore"
    admin = create_engine(source, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{restored}"'))
            connection.execute(text(f'CREATE DATABASE "{restored}"'))
        dump = run([*tools, "pg_dump", "--format=custom", "--dbname", tool_url(source.database)])
        backup = io.BytesIO()
        encrypt(io.BytesIO(dump), backup, KEY)
        assert dump[:5] == b"PGDMP" and b"PGDMP" not in backup.getvalue()
        assert SYNTHETIC_CVS[0]["text"][:20].encode() not in dump  # CV content is sealed even inside the dump.
        plain = io.BytesIO()
        decrypt(io.BytesIO(backup.getvalue()), plain, KEY)
        run([*tools, "pg_restore", "--exit-on-error", "--dbname", tool_url(restored)], stdin=plain.getvalue())
        report = verify(source.set(database=restored), master_key())
        original = verify(source, master_key())
        assert report["alembic_version"] == original["alembic_version"]
        assert report["rows"] == original["rows"]
        assert report["cv_versions_opened"] == original["cv_versions_opened"] == 1
        assert "cv_versions" in report["row_level_security"] and report["audit_log_append_only"]
        with pytest.raises(DecryptionFailed):  # Without the data key, no CV opens.
            verify(source.set(database=restored), bytes(32))
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{restored}" WITH (FORCE)'))
        admin.dispose()
