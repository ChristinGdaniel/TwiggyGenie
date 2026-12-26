"""Pydantic schemas for the simulated payment gateway."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MockPaymentRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=128)
    method: Literal["UPI", "CARD", "COD"]
    simulate_outcome: Literal["SUCCESS", "FAILURE"] = "SUCCESS"


class PaymentResponse(BaseModel):
    id: int
    confirmation_id: str
    transaction_reference: str | None
    amount: float
    currency: str
    method: str
    status: str
    order_id: int | None
    created_at: datetime
    paid_at: datetime | None


class PaymentHistoryResponse(BaseModel):
    payments: list[PaymentResponse]
    total: int