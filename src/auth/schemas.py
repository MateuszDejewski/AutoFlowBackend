#Responsible for defining schemas for authentication-related requests and responses, including customer registration, login, token refresh, and authentication profiles

import uuid

from pydantic import BaseModel, EmailStr, Field

from src.core.security import ActorRole

class CustomerRegisterRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=5, max_length=30)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class CustomerLoginRequest(BaseModel):
    email: EmailStr
    password: str
    push_token: str | None = Field(default=None, max_length=512)

class StaffLoginRequest(BaseModel):
    email: EmailStr
    password: str

class RefreshTokenRequest(BaseModel):
    refresh_token: str

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: ActorRole

class CurrentActorResponse(BaseModel):
    #Profile of the logged-in account (customer or employee); phone is set only for customers
    id: uuid.UUID
    first_name: str
    last_name: str
    email: EmailStr
    role: ActorRole
    phone: str | None = None

class CustomerAuthProfile(BaseModel):
    id: uuid.UUID
    first_name: str
    last_name: str
    phone: str
    email: EmailStr
    is_active: bool

    model_config = {"from_attributes": True}