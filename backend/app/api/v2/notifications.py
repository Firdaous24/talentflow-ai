"""In-app notifications (phase 10), for every signed-in account.

Created only under the explicit, revocable `notifications` consent (granted or
withdrawn with PUT /me/consents/notifications); never sent by e-mail. Each person reads,
marks and deletes their own notifications only: another account's identifier answers 404,
exactly like an unknown one.
"""

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.v2.deps import DbDep, api_error, current_user
from app.api.v2.discovery import counts_of
from app.api.v2.discovery_schemas import NotificationOut, Notifications
from app.db.models import User, utcnow
from app.storage import notifications

router = APIRouter(prefix="/me/notifications", tags=["Notifications"])
Signed = Depends(current_user)


def out(view: notifications.View) -> NotificationOut:
    row = view.row
    return NotificationOut(
        id=row.id, kind=row.kind, created_at=row.created_at, read_at=row.read_at, job_id=row.job_offer_id, job_title=view.job_title,
        organization=view.organization, still_public=view.still_public, match_id=row.match_id, alias=view.alias,
        counts=counts_of(view.counts) if view.counts is not None else None,
    )


def own(db: Session, user: User, notification_id: uuid.UUID):
    row = notifications.own(db, user.id, notification_id)
    if row is None:
        raise api_error(404, "not_found", "Notification not found.")
    return row


@router.get("", response_model=Notifications, summary="My in-app notifications, newest first")
def list_notifications(user: User = Signed, db: Session = DbDep) -> Notifications:
    views = notifications.views(db, user.id)
    return Notifications(
        enabled=notifications.opted_in_since(db, user.id) is not None,
        unread=sum(1 for view in views if view.row.read_at is None), items=[out(view) for view in views],
    )


@router.post("/read-all", status_code=204, summary="Mark all my notifications as read")
def read_all(user: User = Signed, db: Session = DbDep) -> Response:
    notifications.mark_all_read(db, user.id)
    db.commit()
    return Response(status_code=204)


@router.post("/{notification_id}/read", status_code=204, summary="Mark one of my notifications as read")
def read_one(notification_id: uuid.UUID, user: User = Signed, db: Session = DbDep) -> Response:
    row = own(db, user, notification_id)
    row.read_at = row.read_at or utcnow()
    db.commit()
    return Response(status_code=204)


@router.delete("/{notification_id}", status_code=204, summary="Delete one of my notifications")
def delete_one(notification_id: uuid.UUID, user: User = Signed, db: Session = DbDep) -> Response:
    db.delete(own(db, user, notification_id))
    db.commit()
    return Response(status_code=204)


@router.delete("", status_code=204, summary="Delete all my notifications")
def delete_all(user: User = Signed, db: Session = DbDep) -> Response:
    notifications.delete_all(db, user.id)
    db.commit()
    return Response(status_code=204)
