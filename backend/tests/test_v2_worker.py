"""Retention housekeeping run by the worker."""

from datetime import timedelta

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session
from v2_helpers import sign_up

from app.db.models import AuditLog, WebhookEvent, utcnow
from app.worker import run_once


def test_worker_purges_old_audit_entries_and_webhook_deliveries(v2_client, v2_env):
    sign_up(v2_client, "worker@example.com")
    engine = create_engine(v2_env)
    with Session(engine) as session:
        session.execute(text("INSERT INTO audit_log (action, at) VALUES ('old', now() - interval '13 months')"))
        session.add(WebhookEvent(id="msg_fictional_delivery"))
        session.commit()
        before = session.scalar(select(func.count()).select_from(AuditLog))
        assert run_once(session) == {
            "inactivity_notices": 0, "inactive_accounts": 0, "closed_offers": 0, "expired_imports": 0, "expired_reports": 0,
            "notifications": 0, "webhook_events": 0, "audit_log": 1, "orphan_files": 0, "clerk_deletions": 0,
        }
        # Nothing young was touched: the delivery id and recent audit entries remain.
        assert session.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        # The pass itself is logged, with its counts only (phase 11).
        assert session.scalar(select(func.count()).select_from(AuditLog)) == before - 1 + 1
        assert session.scalar(select(AuditLog.details).where(AuditLog.action == "retention.purged")) == {"audit_log": 1}
        assert run_once(session, now=utcnow() + timedelta(hours=25))["webhook_events"] == 1
        assert session.scalar(select(func.count()).select_from(WebhookEvent)) == 0
    engine.dispose()
    assert v2_client.get("/api/v2/me/account").status_code == 200  # Sessions are Clerk's: nothing here expires them.
