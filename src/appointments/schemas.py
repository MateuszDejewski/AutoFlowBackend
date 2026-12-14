#Responsible for defining schemas for Appointment endpoints, including slot availability, booking, updates, order intake, and manager dashboard responses

import datetime
import uuid

from pydantic import BaseModel, Field

from src.appointments.models import AppointmentStatus
from src.orders.models import OrderPriority

class AvailableSlotResponse(BaseModel):
    start_time: datetime.datetime
    end_time: datetime.datetime
    free_workstations_count: int

class AppointmentCreateRequest(BaseModel):
    vehicle_id: uuid.UUID
    start_time: datetime.datetime
    end_time: datetime.datetime | None = None
    description: str | None = Field(default=None, max_length=2000)

class AppointmentUpdateRequest(BaseModel):
    station_id: uuid.UUID | None = None
    start_time: datetime.datetime | None = None
    end_time: datetime.datetime | None = None
    status: AppointmentStatus | None = None
    description: str | None = Field(default=None, max_length=2000)

class CreateOrderFromAppointmentRequest(BaseModel):
    mileage_at_intake: int = Field(ge=0)
    priority: OrderPriority = OrderPriority.NORMAL
    mechanic_id: uuid.UUID | None = None
    deadline: datetime.date | None = None
    description: str | None = Field(default=None, min_length=1, max_length=2000)

class AppointmentResponse(BaseModel):
    id: uuid.UUID
    customer_id: uuid.UUID
    vehicle_id: uuid.UUID
    station_id: uuid.UUID
    order_id: uuid.UUID | None
    status: AppointmentStatus
    description: str | None
    start_time: datetime.datetime
    end_time: datetime.datetime

    #Denormalized display fields (read-only)
    customer_name: str
    customer_phone: str
    vehicle_name: str
    registration_number: str
    station_name: str

    model_config = {"from_attributes": True}

class WorkstationSlotSummary(BaseModel):
    appointment_id: uuid.UUID
    start_time: datetime.datetime
    end_time: datetime.datetime
    vehicle_registration: str
    status: AppointmentStatus

class WorkstationUtilizationResponse(BaseModel):
    station_id: uuid.UUID
    station_name: str
    appointments_count: int
    booked_minutes: int
    capacity_minutes: int
    slots: list[WorkstationSlotSummary]

class ManagerCalendarDashboardResponse(BaseModel):
    date: datetime.date
    appointments_today: int
    pending_acceptance: int
    active_workstations: int
    total_workstations: int
    workstations: list[WorkstationUtilizationResponse]