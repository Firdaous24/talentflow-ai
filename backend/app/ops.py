"""Operator commands (`python -m app.ops <command>`).

- `purge_unlinked_accounts [--apply]`: accounts made before Clerk (ADR 0001) have no
  `clerk_user_id` and can no longer sign in. Migration 0008 deletes nothing; this command
  erases them completely (design §5.3) when the owner decides. Without `--apply` it only
  counts them. Only counts are printed, never an address.
"""

import argparse
import sys

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import rls
from app.db.models import User
from app.db.session import get_engine
from app.storage import accounts


def purge_unlinked_accounts(session: Session, apply: bool) -> int:
    settings = get_settings()
    unlinked = select(User).where(User.clerk_user_id.is_(None))
    if not apply:
        return session.scalar(select(func.count()).select_from(unlinked.subquery())) or 0
    originals: list[str] = []
    users = session.scalars(unlinked).all()
    for user in users:
        originals += accounts.erase(session, settings, user, delete_identity=False, reason="unlinked_before_clerk")
    session.commit()
    accounts.remove_files(originals)
    return len(users)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.ops")
    commands = parser.add_subparsers(dest="command", required=True)
    purge = commands.add_parser("purge_unlinked_accounts", help="erase the accounts made before Clerk (dry run unless --apply)")
    purge.add_argument("--apply", action="store_true", help="erase them; without it, only count them")
    arguments = parser.parse_args(argv)
    with rls.system_session(Session(get_engine())) as session:
        count = purge_unlinked_accounts(session, arguments.apply)
    if arguments.apply:
        print(f"Erased {count} account(s) without a Clerk identity.")
    else:
        print(f"{count} account(s) without a Clerk identity. Nothing erased (dry run); add --apply to erase them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
