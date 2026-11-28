#Responsible for defining schemas for Estimate and Payment endpoints, including creation, decisions, payment registration, and balance responses

import datetime
import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from src.billing.models import EstimateStatus, PaymentMethod

class EstimateCreateRequest(BaseModel):
    labor_cost: Decimal = Field(ge=Decimal("0.00"), max_digits=10, decimal_places=2)

class EstimateUpdateRequest(BaseModel):
    labor_cost: Decimal = Field(ge=Decimal("0.00"), max_digits=10, decimal_places=2)

class EstimateDecisionRequest(BaseModel):
    decision: Literal[EstimateStatus.ACCEPTED, EstimateStatus.REJECTED]

class EstimateResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    labor_cost: Decimal
    parts_cost: Decimal
    total: Decimal
    status: EstimateStatus

    model_config = {"from_attributes": True}

class PaymentCreateRequest(BaseModel):
    amount: Decimal = Field(gt=Decimal("0.00"), max_digits=10, decimal_places=2)
    method: PaymentMethod
    paid_at: datetime.datetime | None = None

class PaymentUpdateRequest(BaseModel):
    amount: Decimal | None = Field(default=None, gt=Decimal("0.00"), max_digits=10, decimal_places=2)
    method: PaymentMethod | None = None
    paid_at: datetime.datetime | None = None

class PaymentResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    amount: Decimal
    method: PaymentMethod
    paid_at: datetime.datetime

    model_config = {"from_attributes": True}

class OrderPaymentSummaryResponse(BaseModel):
    order_id: uuid.UUID
    estimate_total: Decimal | None
    total_paid: Decimal
    remaining_balance: Decimal | None
    is_paid: bool
    payments: list[PaymentResponse]