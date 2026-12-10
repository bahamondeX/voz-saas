"""A disposable local store for confirming Sheets fixture changes."""

import json
from dataclasses import replace
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import Operation
from .security import digest


def confirmation_enabled(db):
    config = settings()
    if not (config.drive_fixture_enabled and config.studio_drive_fixture_sheet_confirm):
        return False
    url = db.get_bind().url
    return (
        (url.get_backend_name() == "sqlite" and url.database in (None, "", ":memory:"))
        or (url.get_backend_name() == "postgresql" and url.host in ("localhost", "127.0.0.1")
            and url.database == "voz_platform_test")
    )


def copy_key(workspace_id, file_id, sheet_id):
    return "sheet-fixture-copy:" + digest(f"{workspace_id}/{file_id}/{sheet_id}")


def receipt_key(workspace_id, fingerprint):
    return "sheet-fixture-receipt:" + digest(f"{workspace_id}/{fingerprint}")


def recorded_receipt(db, workspace_id, fingerprint):
    row = db.get(Operation, receipt_key(workspace_id, fingerprint))
    return json.loads(row.data) if row and row.workspace_id == workspace_id else None


def current_sheet(db, workspace_id, file_id, sheet_id, base):
    if not confirmation_enabled(db):
        return base
    row = db.get(Operation, copy_key(workspace_id, file_id, sheet_id))
    copy = json.loads(row.data) if row else {}
    if copy.get("baseRevision") != base.revision:
        return base
    return replace(base, revision=copy["revision"], literal_changes=tuple(copy["cells"].items()))


def apply_fixture_copy(db, workspace_id, plan, base_revision):
    """Stage the isolated copy and its receipt together, or roll back both."""
    key = copy_key(workspace_id, plan["file"]["id"], plan["sheet"])
    row = db.get(Operation, key)
    previous = json.loads(row.data) if row else {}
    if previous.get("baseRevision") != base_revision:
        previous = {}
    if previous.get("revision", base_revision) != plan["revision"]:
        raise HTTPException(409, "La copia ficticia cambió. Revisa el rango de nuevo.")
    revision = str(uuid4())
    values = {**previous.get("cells", {}), **{edit["cell"]: edit["after"]["value"] for edit in plan["changes"]}}
    payload = json.dumps({"baseRevision": base_revision, "revision": revision, "cells": values})
    if row:
        changed = db.execute(update(Operation).where(
            Operation.id == key, Operation.data == row.data,
        ).values(data=payload)).rowcount
        if changed != 1:
            raise HTTPException(409, "La copia ficticia cambió. Revisa el rango de nuevo.")
    else:
        db.add(Operation(id=key, workspace_id=workspace_id, kind="sheet-fixture-copy", data=payload))

    fingerprint = plan["digest"]
    receipt = {
        "fixture": True, "status": "confirmed", "digest": fingerprint, "revision": revision,
        "fileId": plan["file"]["id"], "sheet": plan["sheet"], "range": plan["range"],
        "cells": [edit["cell"] for edit in plan["changes"]],
    }
    db.add(Operation(id=receipt_key(workspace_id, fingerprint), workspace_id=workspace_id,
                     kind="sheet-fixture-receipt", status="done", data=json.dumps(receipt)))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if existing := recorded_receipt(db, workspace_id, fingerprint):
            return existing
        raise HTTPException(409, "La copia ficticia cambió. Revisa el rango de nuevo.") from None
    return receipt
