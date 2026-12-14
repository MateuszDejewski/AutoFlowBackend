#Responsible for routing Auth endpoints, including customer registration, login, staff login, and token refresh

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth import service
from src.auth.dependencies import AuthenticatedActor, get_current_actor
from src.auth.schemas import (
    CurrentActorResponse,
    CustomerAuthProfile,
    CustomerLoginRequest,
    CustomerRegisterRequest,
    RefreshTokenRequest,
    StaffLoginRequest,
    TokenResponse,
)
from src.db.session import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])

@router.post("/register", response_model=CustomerAuthProfile,status_code=status.HTTP_201_CREATED)
async def register_customer(payload: CustomerRegisterRequest, db: AsyncSession = Depends(get_db)) -> CustomerAuthProfile:
    customer = await service.register_customer(db, payload)
    return CustomerAuthProfile.model_validate(customer)

@router.post("/login/customer", response_model=TokenResponse)
async def login_customer(payload: CustomerLoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    return await service.login_customer(db, payload)

@router.post("/login/staff", response_model=TokenResponse)
async def login_staff(payload: StaffLoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    return await service.login_staff(db, payload)

@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(payload: RefreshTokenRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    return await service.refresh_access_token(db, payload.refresh_token)

@router.get("/me", response_model=CurrentActorResponse)
async def get_me(actor: AuthenticatedActor = Depends(get_current_actor)) -> CurrentActorResponse:
    account = actor.customer if actor.customer is not None else actor.user
    return CurrentActorResponse(
        id=actor.id,
        first_name=account.first_name,
        last_name=account.last_name,
        email=account.email,
        role=actor.role,
        phone=actor.customer.phone if actor.customer is not None else None,
    )