#Responsible for defining schemas for User requests and responses, including employee creation, employee response, customer status response, and account status update

import uuid

from pydantic import BaseModel, EmailStr, Field

from src.users.models import UserRole

class EmployeeCreateRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole

class EmployeeResponse(BaseModel):
    id: uuid.UUID
    first_name: str
    last_name: str
    email: EmailStr
    role: UserRole
    is_active: bool

    model_config = {"from_attributes": True}

class CustomerStatusResponse(BaseModel):
    id: uuid.UUID
    first_name: str
    last_name: str
    phone: str
    email: EmailStr
    is_active: bool

    model_config = {"from_attributes": True}

class AccountStatusUpdate(BaseModel):
    is_active: bool