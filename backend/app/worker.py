"""Background worker (`python -m app.worker`).

Work queue (phase 8), polled every WORKER_POLL_SECONDS (2 s by default):
- parses queued bulk-import files (`import_items`, `FOR UPDATE SKIP LOCKED`) into
  imported profiles waiting for the recruiter's review; the encrypted PDF and its
  key are erased once handled;
- computes pending matches with `compare_job` (new confirmations, changed criteria);
- renders requested PDF evidence reports (phase 9), sealed with the CV version's key;
- keeps the coverage of open, public offers by registered candidates' confirmed CVs in
  step, then computes it (phase 10: recommendations and discovery read the same rows),
  and announces a newly published offer, in the application only, to candidates who
  opted in to notifications before its publication.
The API never parses an imported file itself, so a batch of 200 never blocks it.

Retention pass, every WORKER_INTERVAL_SECONDS (one hour by default), deletes:
- imported profiles 90 days after their import (decision A2), with their CV
  versions, data keys and matches;
- PDF evidence reports 30 days after their request (design §5.4);
- in-app notifications 90 days after their creation;
- expired or idle sessions (absolute 7 days, idle 12 hours);
- e-mail tokens that expired or were used more than a day ago;
- audit entries older than 12 months (decision A3; the append-only trigger allows nothing younger);
- encrypted original PDF files whose CV version no longer exists (older than one hour,
  so an upload in progress is never touched). Their data key is already deleted, so
  they were unreadable; removing them completes the deletion;
- (phase 11, `app.retention`) candidate accounts inactive for 12 months, 30 days after an
  e-mail notice sent at 11 months, and offers closed for 6 months.

Each pass that purged something leaves one `retention.purged` audit entry with the counts.
Only counts are logged, never personal data.
"""

import logging
import os
import signal
import threading
import time
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, or_, select, text
from sqlalchemy.orm import Session

from app import retention
from app.api.v2.deps import SESSION_IDLE
from app.core.config import Settings, get_settings
from app.db import rls
from app.db.models import AuthSession, CVVersion, EmailToken, utcnow
from app.db.session import get_engine
from app.storage import discovery, files, matching, notifications, reports
from app.storage.audit import audit
from app.storage.crypto import EncryptionNotConfigured, master_key

USED_TOKEN_GRACE = timedelta(days=1)
ORPHAN_FILE_GRACE = timedelta(hours=1)
logger = logging.getLogger("talentflow.worker")


def sweep_orphan_files(session: Session, now: datetime) -> int:
    directory = files.files_directory()
    if not directory.is_dir():
        return 0
    stale = [path for path in directory.iterdir() if path.suffix in {".bin", ".tmp"} and now.timestamp() - path.stat().st_mtime >= ORPHAN_FILE_GRACE.total_seconds()]
    ids = {}
    for path in stale:
        try:
            ids[path] = uuid.UUID(path.stem)
        except ValueError:
            ids[path] = None
    known = set(session.scalars(select(CVVersion.id).where(CVVersion.id.in_([value for value in ids.values() if value]))).all()) if ids else set()
    removed = 0
    for path in stale:
        if path.suffix == ".bin" and ids[path] in known:
            continue
        path.unlink(missing_ok=True)
        removed += 1
    return removed


def run_once(session: Session, now: datetime | None = None, settings: Settings | None = None) -> dict[str, int]:
    now = now or utcnow()
    settings = settings or get_settings()
    counts = retention.run(session, settings, now)
    counts |= {
        "expired_imports": matching.expire_imported(session, now),
        "expired_reports": reports.expire(session, now),
        "notifications": notifications.expire(session, now),
        "sessions": session.execute(delete(AuthSession).where(or_(AuthSession.expires_at <= now, AuthSession.last_seen_at <= now - SESSION_IDLE)).execution_options(synchronize_session=False)).rowcount,
        "email_tokens": session.execute(delete(EmailToken).where(or_(EmailToken.expires_at <= now, EmailToken.used_at <= now - USED_TOKEN_GRACE)).execution_options(synchronize_session=False)).rowcount,
        # The database clock and interval, exactly as the append-only trigger checks them; the
        # application role cannot delete audit entries itself (migration 0007).
        "audit_log": session.scalar(text("SELECT audit_log_purge()")),
    }
    session.commit()
    counts["orphan_files"] = sweep_orphan_files(session, now)
    purged = {name: count for name, count in counts.items() if count}
    if purged:
        audit(session, settings, "retention.purged", **purged)
        session.commit()
    return counts


def drain(session: Session, master: bytes, max_files: int = 20, max_matches: int = 200, max_reports: int = 10, max_coverages: int = 200) -> dict[str, int]:
    """One queue round: parse up to `max_files` imported files, compute pending matches,
    sync and compute public-offer coverages, then render reports."""
    parsed = 0
    while parsed < max_files and matching.process_next(session, master):
        parsed += 1
    computed = matching.compute_pending(session, master, limit=max_matches)
    coverages = discovery.sync(session) + discovery.compute_pending(session, master, limit=max_coverages)
    rendered = 0
    while rendered < max_reports and reports.render_next(session, master):
        rendered += 1
    return {"files": parsed, "matches": computed, "coverages": coverages, "reports": rendered}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    interval = float(os.environ.get("WORKER_INTERVAL_SECONDS", "3600"))
    poll = float(os.environ.get("WORKER_POLL_SECONDS", "2"))
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    logger.info("worker started (queue every %.0f s, retention every %.0f s)", poll, interval)
    next_retention = 0.0
    while not stop.is_set():
        try:
            with rls.system_session(Session(get_engine())) as session:
                if time.monotonic() >= next_retention:
                    logger.info("retention pass: %s", run_once(session))
                    next_retention = time.monotonic() + interval
                try:
                    done = drain(session, master_key())
                except EncryptionNotConfigured:
                    done = {"files": 0, "matches": 0, "coverages": 0, "reports": 0}
                if any(done.values()):
                    logger.info("queue: %s", done)
        except Exception:
            logger.exception("worker pass failed")
        stop.wait(poll)
    logger.info("worker stopped")


if __name__ == "__main__":
    main()
