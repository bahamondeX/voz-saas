"""Small response vocabulary shared by local Studio reconciliation paths."""

from typing import Literal

from pydantic import BaseModel, Field

ReviewState = Literal["pending", "sent", "uncertain", "rejected", "cancelled", "expired", "revoked", "stale"]


class ReceiptSummary(BaseModel):
    fixture: Literal[True] = True
    status: Literal["confirmed"] = "confirmed"
    operationId: str
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    recordedAt: int = Field(gt=0)
