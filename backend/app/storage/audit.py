"""The append-only audit log (design §5.5): pseudonymous actor, never an e-mail, a password or content."""

import uuid

from sqlalchemy.orm import Session

from app.auth.security import pseudonym
from app.core.config import Settings
from app.db.models import AuditLog


def audit(db: Session, settings: Settings, action: str, actor_id: uuid.UUID | None = None, target_type: str | None = None, target_id: uuid.UUID | None = None, **details: object) -> None:
    """Pseudonymous, content-free audit entry, committed with the caller's transaction.

    A user target is never stored by raw identifier: the keyed `actor_ref` is the
    only link, so entries kept after an account deletion identify nobody."""
    if target_type == "user":
        target_id = None
    db.add(AuditLog(actor_ref=pseudonym(settings.secret_key, actor_id) if actor_id else None, action=action, target_type=target_type, target_id=target_id, details=details))
