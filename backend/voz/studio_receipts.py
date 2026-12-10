"""Small response vocabulary shared by local Studio reconciliation paths."""

from typing import Literal

from pydantic import BaseModel, Field

from .security import seal

ReviewState = Literal["pending", "sent", "uncertain", "rejected", "cancelled", "expired", "revoked", "stale"]


class ReceiptSummary(BaseModel):
    fixture: Literal[True] = True
    status: Literal["confirmed"] = "confirmed"
    operationId: str
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    recordedAt: int = Field(gt=0)



def finish_fixture_review(row, review, status, *, recorded_at=None):
    """Redact the reviewed payload while retaining the actor and digest for reconciliation."""
    summary = {"actor": review["actor"], "digest": review["digest"]}
    if recorded_at is not None:
        summary["recordedAt"] = recorded_at
    row.status = status
    row.data = seal(summary)
