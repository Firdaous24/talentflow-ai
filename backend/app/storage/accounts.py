"""Complete account deletion (design §5.3), shared by `DELETE /api/v2/me`, the retention pass
that deletes inactive candidate accounts (§5.4, phase 11) and the deletion of a Clerk user
(webhook or daily reconciliation, ADR 0001).

Consents, memberships, the candidate profile, its CV versions, their data keys
(crypto-shredding), private job posts and notifications cascade in the database. An
organization goes with its last member; otherwise ownership passes to the oldest remaining
member. When the deletion starts here, the Clerk user is queued for deletion too
(`clerk_deletions`, flushed by `app.storage.identity`): local erasure never waits for Clerk.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db import rls
from app.db.models import CandidateProfile, ClerkDeletion, CVVersion, Membership, Organization, User
from app.storage import files
from app.storage.audit import audit


def original_refs(db: Session, user_id: uuid.UUID) -> list[str]:
    """Encrypted original PDF files of the account's CV versions (only when originals are kept)."""
    statement = select(CVVersion.original_file_ref).join(CandidateProfile).where(CandidateProfile.user_id == user_id, CVVersion.original_file_ref.is_not(None))
    return [reference for reference in db.scalars(statement).all() if reference]


def erase(db: Session, settings: Settings, user: User, *, delete_identity: bool = True, **details: object) -> list[str]:
    """Delete the account in the caller's transaction and return the original files to remove
    once it is committed (their data keys are gone with it, so they are already unreadable).
    `delete_identity` is False when Clerk already deleted the user (webhook, reconciliation)."""
    with rls.system_scope(db):  # Every organization the account belongs to, and their other members.
        if delete_identity and user.clerk_user_id and db.get(ClerkDeletion, user.clerk_user_id) is None:
            db.add(ClerkDeletion(clerk_user_id=user.clerk_user_id))
        originals = _erase(db, settings, user, **details)
        db.flush()  # The deletions run here, still in that scope.
    return originals


def _erase(db: Session, settings: Settings, user: User, **details: object) -> list[str]:
    # Read before any pending deletion, so no autoflush runs in the middle of it.
    originals = original_refs(db, user.id)
    for membership in list(user.memberships):
        others = db.scalars(select(Membership).where(Membership.organization_id == membership.organization_id, Membership.user_id != user.id).order_by(Membership.created_at)).all()
        if not others:
            # Nobody else can administer it: the organization goes with its last member.
            audit(db, settings, "organization.deleted", user.id, "organization", membership.organization_id, reason="last_member_deleted")
            db.delete(db.get(Organization, membership.organization_id))
        elif membership.org_role == "owner" and not any(item.org_role == "owner" for item in others):
            others[0].org_role = "owner"
    audit(db, settings, "account.deleted", user.id, "user", user.id, role=user.role, **details)
    db.delete(user)
    return originals


def remove_files(references: list[str]) -> None:
    for reference in references:
        # The worker also sweeps orphans, so a file left behind by a crash goes later.
        files.remove(reference)
