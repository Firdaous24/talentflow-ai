"""Encrypted backups and restore checks (phase 11, design §5.5 and §9).

`pg_dump --format=custom` output is encrypted as a stream, so a backup never exists in clear
on disk. Usage (see docs/BACKUP_RUNBOOK.md and ops/*.sh):

    pg_dump ... | python -m app.backup encrypt > backup.tfbak
    python -m app.backup decrypt < backup.tfbak | pg_restore ...
    python -m app.backup verify --database <restored database name>

Format (version 1): `TFBK` | version (1 byte) | chunk size (4 bytes) | file id (16 bytes),
then chunks, each `length (4 bytes) | AES-256-GCM ciphertext and tag`. The key of each file is
derived from TALENTFLOW_BACKUP_KEY and the random file id (HKDF-SHA256); each nonce holds a
random prefix, the chunk counter and a final-chunk flag, and the header is authenticated with
every chunk. A modified, reordered, truncated or extended backup fails to decrypt.

TALENTFLOW_BACKUP_KEY is distinct from TALENTFLOW_DATA_KEY and is kept apart from the backups.
CV content inside a backup stays sealed with its own data keys as well (envelope encryption):
restoring a backup without TALENTFLOW_DATA_KEY yields no readable CV.
"""

import argparse
import base64
import binascii
import os
import struct
import sys
from collections.abc import Iterator
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

BACKUP_KEY_ENV = "TALENTFLOW_BACKUP_KEY"
MAGIC = b"TFBK"
VERSION = 1
CHUNK = 1 << 20
FILE_ID_BYTES = 16
NONCE_PREFIX_BYTES = 7
TAG_BYTES = 16
HEADER = struct.Struct(">4sBI16s")


class BackupError(RuntimeError):
    """The key is missing or wrong, or the backup was altered, truncated or extended."""


def parse_key(value: str) -> bytes:
    value = value.strip()
    if not value or value.lower().startswith("change-me"):
        raise BackupError(f"Generate {BACKUP_KEY_ENV} (32 random bytes, base64url), distinct from the data key.")
    try:
        key = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (binascii.Error, ValueError) as error:
        raise BackupError(f"{BACKUP_KEY_ENV} must be base64url.") from error
    if len(key) != 32:
        raise BackupError(f"{BACKUP_KEY_ENV} must decode to exactly 32 bytes.")
    return key


def backup_key() -> bytes:
    return parse_key(os.environ.get(BACKUP_KEY_ENV, ""))


def _file_key(key: bytes, file_id: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=file_id, info=b"talentflow-backup-v1").derive(key)


def _nonce(prefix: bytes, counter: int, final: bool) -> bytes:
    return prefix + struct.pack(">I", counter) + (b"\x01" if final else b"\x00")


def _chunks(source: BinaryIO, size: int) -> Iterator[tuple[bytes, bool]]:
    """Read `source` in chunks, flagging the last one (an empty input is one empty final chunk)."""
    current = source.read(size)
    while True:
        following = source.read(size)
        yield current, not following
        if not following:
            return
        current = following


def encrypt(source: BinaryIO, target: BinaryIO, key: bytes, chunk_size: int = CHUNK) -> None:
    file_id = os.urandom(FILE_ID_BYTES)
    header = HEADER.pack(MAGIC, VERSION, chunk_size, file_id)
    aead = AESGCM(_file_key(key, file_id))
    # The nonce prefix is derived from the file id, so every nonce is unique under the file key.
    prefix = file_id[:NONCE_PREFIX_BYTES]
    target.write(header)
    for counter, (plain, final) in enumerate(_chunks(source, chunk_size)):
        sealed = aead.encrypt(_nonce(prefix, counter, final), plain, header)
        target.write(struct.pack(">I", len(sealed)) + sealed)


def decrypt(source: BinaryIO, target: BinaryIO, key: bytes) -> None:
    header = source.read(HEADER.size)
    if len(header) != HEADER.size:
        raise BackupError("Not a TalentFlow backup (header too short).")
    magic, version, chunk_size, file_id = HEADER.unpack(header)
    if magic != MAGIC or version != VERSION or not 0 < chunk_size <= 1 << 26:
        raise BackupError("Not a TalentFlow backup, or an unknown format version.")
    aead = AESGCM(_file_key(key, file_id))
    prefix = file_id[:NONCE_PREFIX_BYTES]
    counter = 0
    while True:
        raw_length = source.read(4)
        if len(raw_length) != 4:
            raise BackupError("The backup is truncated: its final chunk is missing.")
        (length,) = struct.unpack(">I", raw_length)
        if not TAG_BYTES <= length <= chunk_size + TAG_BYTES:
            raise BackupError("The backup is damaged (impossible chunk length).")
        sealed = source.read(length)
        if len(sealed) != length:
            raise BackupError("The backup is truncated inside a chunk.")
        for final in (False, True):
            try:
                plain = aead.decrypt(_nonce(prefix, counter, final), sealed, header)
            except InvalidTag:
                continue
            target.write(plain)
            break
        else:
            raise BackupError("The backup does not open with this key, or it was modified or reordered.")
        if final:
            if source.read(1):
                raise BackupError("The backup has data after its final chunk.")
            return
        counter += 1


def verify(database_url, master: bytes) -> dict:
    """Check a restored database: schema version, row counts, row-level security, and every CV
    version opened with its data key. Returns counts only, never content."""
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.orm import Session

    from app.db.models import CVVersion
    from app.storage import cv

    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            tables = session.scalars(text("SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace ORDER BY relname")).all()
            report = {
                "alembic_version": session.scalar(text("SELECT version_num FROM alembic_version")),
                "rows": {table: session.scalar(text(f'SELECT count(*) FROM "{table}"')) for table in tables},
                "row_level_security": session.scalars(text("SELECT relname FROM pg_class WHERE relrowsecurity AND relnamespace = 'public'::regnamespace ORDER BY relname")).all(),
                "audit_log_append_only": session.scalar(text("SELECT count(*) FROM pg_trigger WHERE tgrelid = 'audit_log'::regclass AND NOT tgisinternal")) > 0,
            }
            opened = 0
            for version in session.scalars(select(CVVersion)):
                cv.read_text(master, version)
                cv.read_parsed(master, version)
                opened += 1
            report["cv_versions_opened"] = opened
    finally:
        engine.dispose()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.backup", description="Encrypted backups (stdin to stdout) and restore checks.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("encrypt", help="encrypt stdin (a pg_dump) to stdout")
    commands.add_parser("decrypt", help="decrypt stdin (a .tfbak backup) to stdout")
    check = commands.add_parser("verify", help="check a restored database (counts only)")
    check.add_argument("--database", required=True, help="name of the restored database, on the configured server")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "encrypt":
            encrypt(sys.stdin.buffer, sys.stdout.buffer, backup_key())
        elif arguments.command == "decrypt":
            decrypt(sys.stdin.buffer, sys.stdout.buffer, backup_key())
        else:
            import json

            from app.core.config import database_url
            from app.storage.crypto import master_key

            if arguments.database == database_url().database:
                raise BackupError("Verify a restored copy, never the live database.")
            report = verify(database_url().set(database=arguments.database), master_key())
            json.dump(report, sys.stdout, indent=2, sort_keys=True)
            sys.stdout.write("\n")
        sys.stdout.flush()
    except BackupError as error:
        print(f"backup: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
