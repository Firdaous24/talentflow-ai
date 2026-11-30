"""Repository for PDF evidence reports (phase 9).

A recruiter's request only queues the report; the worker renders it (`FOR UPDATE
SKIP LOCKED`, stuck jobs requeued, three attempts) from the match's current
comparison and seals the PDF with the CV version's data key. The report is
anonymous unless the identity had been revealed before the request. Reports are
deleted 30 days after the request (design §5.4) and with their match or version.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db.models import CVVersion, EvidenceReport, JobOffer, Match, Organization, utcnow
from app.services.report_pdf import ReportInput, render_report
from app.storage import cv as store
from app.storage import matching, workflows
from app.storage.crypto import DecryptionFailed, open_sealed, seal

REPORT_RETENTION = timedelta(days=30)
STUCK_AFTER = timedelta(minutes=10)
MAX_ATTEMPTS = 3


def _context(report: EvidenceReport) -> str:
    return f"evidence_report|{report.id}|pdf"


def request(db: Session, match: Match, actor_id: uuid.UUID, locale: str) -> EvidenceReport:
    now = utcnow()
    report = EvidenceReport(
        organization_id=match.organization_id, match_id=match.id, cv_version_id=match.cv_version_id, requested_by=actor_id, locale=locale,
        include_identity=match.identity_revealed_at is not None, match_computed_at=match.computed_at, created_at=now, expires_at=now + REPORT_RETENTION,
    )
    db.add(report)
    db.flush()
    return report


def org_report(db: Session, organization_id: uuid.UUID, report_id: uuid.UUID) -> EvidenceReport | None:
    """A report of the organization whose match is still visible to it (same rule as the ranking)."""
    visible = matching.visible_matches(organization_id).with_only_columns(Match.id)
    return db.scalar(select(EvidenceReport).where(EvidenceReport.id == report_id, EvidenceReport.organization_id == organization_id, EvidenceReport.match_id.in_(visible)))


def for_match(db: Session, match: Match) -> list[EvidenceReport]:
    return list(db.scalars(select(EvidenceReport).where(EvidenceReport.match_id == match.id).order_by(EvidenceReport.created_at.desc(), EvidenceReport.id.desc())).all())


def read_pdf(db: Session, master: bytes, report: EvidenceReport) -> bytes:
    return open_sealed(store.data_key(master, db.get(CVVersion, report.cv_version_id)), report.pdf_enc, _context(report))


def _fail(report: EvidenceReport, code: str) -> None:
    report.status, report.error_code, report.locked_at, report.pdf_enc = "failed", code, None, None


def _render(db: Session, master: bytes, report: EvidenceReport) -> None:
    match = db.get(Match, report.match_id)
    if match.status != "current" or match.computed_at != report.match_computed_at or match.cv_version_id != report.cv_version_id:
        _fail(report, "match_changed")  # The comparison changed since the request: ask again.
        return
    version = db.get(CVVersion, report.cv_version_id)
    job = db.get(JobOffer, match.job_offer_id)
    comparison = matching.read_comparison(db, master, match)
    name = store.current_profile(master, version).full_name if report.include_identity else None
    review = workflows.acknowledged_review(db, match)
    pdf, pages = render_report(ReportInput(
        locale=report.locale, job_title=job.title, organization=db.get(Organization, match.organization_id).name, alias=match.alias_number,
        identity_name=name, counts=(match.required_documented, match.required_total, match.preferred_documented, match.preferred_total, match.needs_review_count),
        comparisons=comparison.comparisons, criteria_confirmed_at=job.criteria_confirmed_at, profile_confirmed_at=version.confirmed_at, computed_at=match.computed_at,
        review_acknowledged_at=review.acknowledged_at if review else None, generated_at=utcnow(), method=comparison.method,
    ))
    report.pdf_enc = seal(store.data_key(master, version), pdf, _context(report))
    report.status, report.page_count, report.completed_at, report.locked_at, report.error_code = "ready", pages, utcnow(), None, None


def render_next(db: Session, master: bytes) -> bool:
    """Render one queued report. False when the queue is empty."""
    now = utcnow()
    db.execute(update(EvidenceReport).where(EvidenceReport.status == "rendering", EvidenceReport.locked_at < now - STUCK_AFTER, EvidenceReport.attempts < MAX_ATTEMPTS).values(status="queued", locked_at=None))
    for stuck in db.scalars(select(EvidenceReport).where(EvidenceReport.status == "rendering", EvidenceReport.locked_at < now - STUCK_AFTER)).all():
        _fail(stuck, "render_failed")
    db.commit()
    report = db.scalar(select(EvidenceReport).where(EvidenceReport.status == "queued").order_by(EvidenceReport.created_at).limit(1).with_for_update(skip_locked=True))
    if report is None:
        return False
    report.status, report.locked_at, report.attempts = "rendering", now, report.attempts + 1
    db.commit()
    report_id = report.id
    try:
        _render(db, master, report)
        db.commit()
    except DecryptionFailed:
        db.rollback()
        _fail(db.get(EvidenceReport, report_id), "cv_unreadable")
        db.commit()
    except Exception:  # noqa: BLE001 - one broken report never stops the queue; no content is logged.
        db.rollback()
        _fail(db.get(EvidenceReport, report_id), "render_failed")
        db.commit()
    return True


def expire(db: Session, now: datetime | None = None) -> int:
    """Design §5.4: exported reports are kept 30 days."""
    now = now or utcnow()
    return db.execute(delete(EvidenceReport).where(EvidenceReport.expires_at <= now).execution_options(synchronize_session=False)).rowcount
