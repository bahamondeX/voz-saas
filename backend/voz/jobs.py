"""Run once per minute under flock. Polling also covers delayed/missing call webhooks."""

import asyncio

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .config import settings
from .db import SessionLocal, Workspace
from .metering import charge_call, renew_numbers
from .preview import reconcile_previews
from .providers import eleven
from .welcome_phone import enforce_call_deadlines, reconcile_welcome


async def run():
    await enforce_call_deadlines()
    with SessionLocal() as db:
        await reconcile_welcome(db)
        await reconcile_previews(db)
        if settings().usage_billing_enabled:
            for w in db.scalars(select(Workspace).where(Workspace.agent_id.is_not(None))):
                try:
                    cursor = ""
                    for _ in range(100):
                        from urllib.parse import urlencode

                        query = {"agent_id": w.agent_id, "page_size": 100}
                        if cursor:
                            query["cursor"] = cursor
                        result = await eleven("convai/conversations?" + urlencode(query))
                        older = False
                        for c in result.get("conversations", []):
                            if c.get("start_time_unix_secs", 0) < settings().usage_billing_start:
                                older = True
                                continue
                            if c.get("status") not in ("done", "failed"):
                                continue
                            from .db import WalletEntry

                            if db.get(WalletEntry, "call:" + c["conversation_id"]):
                                continue
                            data = await eleven("convai/conversations/" + c["conversation_id"])
                            if data.get("agent_id") == w.agent_id:
                                await charge_call(db, w.id, data)
                                db.commit()
                        cursor = result.get("next_cursor")
                        if older or not result.get("has_more") or not cursor:
                            break
                except (HTTPException, SQLAlchemyError, ValueError, KeyError):
                    db.rollback()
                    print("Usage reconciliation requires review", flush=True)
            renew_numbers(db)
        if settings().payments_enabled:
            from .billing import reconcile_workspace_renewals
            from .db import CreditRenewal
            for wid in db.scalars(select(CreditRenewal.workspace_id).where(CreditRenewal.provider_id.is_not(None)).distinct()):
                try:
                    await reconcile_workspace_renewals(db, wid)
                except (HTTPException, SQLAlchemyError, ValueError, KeyError):
                    db.rollback()
                    print("Credit renewal reconciliation requires review", flush=True)


if __name__ == "__main__":
    asyncio.run(run())
