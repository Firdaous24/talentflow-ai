"""Row-level security context (phase 11, migration 0007).

Every connection of the application engine switches to the `talentflow_app` role, which the
policies apply to. A Session carries its context in `session.info["rls"]`; it is written
into transaction-local settings each time a transaction begins (and at once when it
changes), so it never outlives the transaction nor leaks to the next user of a pooled
connection.

- `app.user_id`: set by `deps.current_identity` once the Clerk session token is checked;
- `app.org_id`: set by `spaces.own_membership` once the membership is checked. It only
  narrows to the route's organization: the policies check the membership themselves;
- `app.scope = 'system'`: the worker, and the cross-tenant steps that are part of the
  design (claim links, notifications to other accounts, complete account deletion),
  each through `system_scope()` so that it stays visible in the code.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, event, text
from sqlalchemy.orm import Session

APP_ROLE = "talentflow_app"
_APPLY = text("SELECT set_config('app.user_id', :user_id, true), set_config('app.org_id', :org_id, true), set_config('app.scope', :scope, true)")


def attach(engine: Engine) -> None:
    """Switch every new connection of this engine to the application role."""

    @event.listens_for(engine, "connect")
    def _switch_role(dbapi_connection, _record) -> None:
        autocommit = dbapi_connection.autocommit
        dbapi_connection.autocommit = True  # SET ROLE must not be undone by a later rollback.
        with dbapi_connection.cursor() as cursor:
            cursor.execute(f"SET ROLE {APP_ROLE}")
        dbapi_connection.autocommit = autocommit


def _parameters(context: dict) -> dict[str, str]:
    return {"user_id": str(context.get("user_id") or ""), "org_id": str(context.get("org_id") or ""), "scope": "system" if context.get("system") else ""}


@event.listens_for(Session, "after_begin")
def _apply_on_begin(session: Session, _transaction, connection) -> None:
    context = session.info.get("rls")
    if context:
        connection.execute(_APPLY, _parameters(context))


def set_context(session: Session, *, user_id: uuid.UUID | None = None, org_id: uuid.UUID | None = None, system: bool | None = None) -> None:
    context = session.info.setdefault("rls", {})
    if user_id is not None:
        context["user_id"] = user_id
    if org_id is not None:
        context["org_id"] = org_id
    if system is not None:
        context["system"] = system
    session.execute(_APPLY, _parameters(context))


@contextmanager
def system_scope(session: Session) -> Iterator[None]:
    """A cross-tenant step that the design requires (never a shortcut for a missing context)."""
    previous = session.info.setdefault("rls", {}).get("system", False)
    set_context(session, system=True)
    try:
        yield
    finally:
        session.info["rls"]["system"] = previous
        if session.is_active:
            session.execute(_APPLY, _parameters(session.info["rls"]))


def system_session(session: Session) -> Session:
    """Mark a whole session (the worker's) as system scope."""
    session.info["rls"] = {"system": True}
    return session
