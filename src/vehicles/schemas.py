#Responsible for defining schemas for Vehicle endpoints, including creation, update, and response

import datetime
import uuid

from pydantic import BaseModel, Field

class VehicleCreateRequest(BaseModel):
    brand: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=100)
    production_year: int = Field(ge=1900, le=2100)
    vin: str = Field(min_length=5, max_length=17)
    registration_number: str = Field(min_length=2, max_length=32)

class VehicleUpdateRequest(BaseModel):
    brand: str | None = Field(default=None, min_length=1, max_length=100)
    model: str | None = Field(default=None, min_length=1, max_length=100)
    production_year: int | None = Field(default=None, ge=1900, le=2100)
    vin: str | None = Field(default=None, min_length=5, max_length=17)
    registration_number: str | None = Field(default=None, min_length=2, max_length=32)

class VehicleInspectionUpdateRequest(BaseModel):
    mileage: int | None = Field(default=None, ge=0)
    next_inspection_date: datetime.date | None = None

class VehicleResponse(BaseModel):
    id: uuid.UUID
    customer_id: uuid.UUID
    brand: str
    model: str
    production_year: int
    vin: str
    registration_number: str
    mileage: int | None
    next_inspection_date: datetime.date | None

    model_config = {"from_attributes": True}