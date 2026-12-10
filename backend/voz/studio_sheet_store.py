"""A disposable local store for confirming Sheets fixture changes."""

import json
import time
from dataclasses import replace
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import Operation
from .security import digest
from .studio_receipts import ReceiptSummary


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


def operation_id(workspace_id, actor_id, fingerprint):
    return str(uuid5(NAMESPACE_URL, f"voz/sheet-fixture/{workspace_id}/{actor_id}/{fingerprint}"))


def receipt_key(operation):
    return "sheet-fixture-receipt:" + operation


class ReceiptRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor: str
    operationId: str
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    recordedAt: int = Field(gt=0)
    revision: str
    fileId: str
    sheet: str
    range: str
    cells: list[str] = Field(min_length=2, max_length=4)

    def confirmation(self):
        return {"fixture": True, "status": "confirmed", **self.model_dump(exclude={"actor"})}

    def summary(self) -> ReceiptSummary:
        return ReceiptSummary(operationId=self.operationId, digest=self.digest, recordedAt=self.recordedAt)


def recorded_receipt(db, workspace_id, actor_id, operation, fingerprint):
    row = db.get(Operation, receipt_key(operation))
    if not row or row.workspace_id != workspace_id or row.kind != "sheet-fixture-receipt" or row.status != "done":
        return None
    try:
        stored = ReceiptRecord.model_validate_json(row.data)
    except ValidationError:
        return None
    if stored.actor != actor_id or stored.operationId != operation or stored.digest != fingerprint:
        return None
    return stored


def uncertain_receipt(db, workspace_id, actor_id, operation, fingerprint):
    row = db.get(Operation, receipt_key(operation))
    return bool(row and row.workspace_id == workspace_id and row.kind == "sheet-fixture-receipt"
                and row.status == "uncertain" and row.data == digest(f"{actor_id}/{fingerprint}"))


def record_uncertain_receipt(db, workspace_id, actor_id, operation, fingerprint):
    db.add(Operation(id=receipt_key(operation), workspace_id=workspace_id,
                     kind="sheet-fixture-receipt", status="uncertain", data=digest(f"{actor_id}/{fingerprint}")))
    db.commit()


def current_sheet(db, workspace_id, file_id, sheet_id, base):
    if not confirmation_enabled(db):
        return base
    row = db.get(Operation, copy_key(workspace_id, file_id, sheet_id))
    copy = json.loads(row.data) if row else {}
    if copy.get("baseRevision") != base.revision:
        return base
    return replace(base, revision=copy["revision"], literal_changes=tuple(copy["cells"].items()))


def apply_fixture_copy(db, workspace_id, actor_id, plan, base_revision):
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
    operation = operation_id(workspace_id, actor_id, fingerprint)
    receipt = ReceiptRecord(
        actor=actor_id, operationId=operation, digest=fingerprint, recordedAt=int(time.time()),
        revision=revision, fileId=plan["file"]["id"], sheet=plan["sheet"], range=plan["range"],
        cells=[edit["cell"] for edit in plan["changes"]],
    )
    db.add(Operation(id=receipt_key(operation), workspace_id=workspace_id,
                     kind="sheet-fixture-receipt", status="done", data=receipt.model_dump_json()))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if existing := recorded_receipt(db, workspace_id, actor_id, operation, fingerprint):
            return existing.confirmation()
        raise HTTPException(409, "La copia ficticia cambió. Revisa el rango de nuevo.") from None
    return receipt.confirmation()
