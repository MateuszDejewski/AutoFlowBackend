#Responsible for defining schemas for Part and OrderPart endpoints, including catalog management, usage registration, and inventory summary responses

import datetime
import uuid
from decimal import Decimal

from pydantic import BaseModel, Field

class PartCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    part_number: str = Field(min_length=1, max_length=100)
    stock_quantity: int = Field(ge=0)
    unit_price: Decimal = Field(ge=Decimal("0.00"), max_digits=10, decimal_places=2)

class PartUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    part_number: str | None = Field(default=None, min_length=1, max_length=100)
    stock_quantity: int | None = Field(default=None, ge=0)
    unit_price: Decimal | None = Field(default=None, ge=Decimal("0.00"), max_digits=10, decimal_places=2)

class PartResponse(BaseModel):
    id: uuid.UUID
    name: str
    part_number: str
    stock_quantity: int
    unit_price: Decimal

    model_config = {"from_attributes": True}

class InventorySummaryResponse(BaseModel):
    catalog_items_count: int
    total_units_in_stock: int
    usage_entries_count: int

class OrderPartCreateRequest(BaseModel):
    part_id: uuid.UUID
    quantity: int = Field(ge=1)

class OrderPartResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    part_id: uuid.UUID
    part_name: str
    part_number: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    created_at: datetime.datetime