#Responsible for defining schemas for ServiceOrder and OrderPhoto endpoints, including updates, task dashboards, and responses

import datetime
import uuid

from pydantic import BaseModel, Field

from src.orders.models import OrderPriority, OrderStatus

class OrderPhotoResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    file_path: str
    created_at: datetime.datetime

    model_config = {"from_attributes": True}

class OrderUpdateRequest(BaseModel):
    status: OrderStatus | None = None
    completion_note: str | None = Field(default=None, max_length=2000)
    priority: OrderPriority | None = None
    mechanic_id: uuid.UUID | None = None
    deadline: datetime.date | None = None
    description: str | None = Field(default=None, min_length=1, max_length=2000)
    mileage_at_intake: int | None = Field(default=None, ge=0)

class ServiceOrderResponse(BaseModel):
    id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    vehicle_id: uuid.UUID
    mechanic_id: uuid.UUID | None
    status: OrderStatus
    priority: OrderPriority
    description: str
    mileage_at_intake: int
    deadline: datetime.date | None
    created_at: datetime.datetime
    completed_at: datetime.datetime | None
    completion_note: str | None
    photos: list[OrderPhotoResponse] = []

    #Denormalized display fields (read-only)
    customer_name: str
    customer_phone: str
    vehicle_name: str
    registration_number: str
    mechanic_name: str | None
    appointment_id: uuid.UUID | None
    appointment_start: datetime.datetime | None
    appointment_end: datetime.datetime | None
    station_name: str | None

    model_config = {"from_attributes": True}

class MechanicTaskDashboardResponse(BaseModel):
    total_tasks: int
    in_progress_count: int
    orders: list[ServiceOrderResponse]