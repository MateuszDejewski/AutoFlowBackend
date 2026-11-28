#Responsible for defining schemas for Customer endpoints, including profile updates, admin updates, and responses

import uuid

from pydantic import BaseModel, EmailStr, Field

from src.vehicles.schemas import VehicleResponse

class CustomerProfileUpdateRequest(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, min_length=5, max_length=30)

class CustomerAdminUpdateRequest(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, min_length=5, max_length=30)
    email: EmailStr | None = None
    is_active: bool | None = None

class CustomerResponse(BaseModel):
    id: uuid.UUID
    first_name: str
    last_name: str
    phone: str
    email: EmailStr
    is_active: bool

    model_config = {"from_attributes": True}

class CustomerWithVehiclesResponse(CustomerResponse):
    vehicles: list[VehicleResponse] = []