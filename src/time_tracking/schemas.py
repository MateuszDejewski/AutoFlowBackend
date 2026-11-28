#Responsible for defining schemas for TimeEntry endpoints, including start/stop actions, manual updates, and summary responses

import datetime
import uuid

from pydantic import BaseModel

class TimeEntryStartRequest(BaseModel):
    order_id: uuid.UUID

class TimeEntryUpdateRequest(BaseModel):
    start_time: datetime.datetime | None = None
    end_time: datetime.datetime | None = None

class TimeEntryResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    order_id: uuid.UUID
    start_time: datetime.datetime
    end_time: datetime.datetime | None
    duration_minutes: int | None

class OrderTimeSummaryResponse(BaseModel):
    order_id: uuid.UUID
    order_number: str
    completed_entries_count: int
    total_minutes: int
    has_active_timer: bool

class MechanicTimeSummaryResponse(BaseModel):
    user_id: uuid.UUID
    first_name: str
    last_name: str
    completed_entries_count: int
    total_minutes: int
    has_active_timer: bool