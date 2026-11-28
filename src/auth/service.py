#Responsible for handling authentication-related operations, including customer registration, login, and token refresh

import uuid

import jwt
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.schemas import (
    CustomerLoginRequest,
    CustomerRegisterRequest,
    StaffLoginRequest,
    TokenResponse,
)
from src.core.security import (
    ActorRole,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from src.customers.models import Customer
from src.users.models import User

async def register_customer(db: AsyncSession, payload: CustomerRegisterRequest) -> Customer:
    normalized_email = payload.email.strip().lower()
    
    existing = await db.scalar(select(Customer).where(Customer.email == normalized_email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A customer with this email already exists.")

    customer = Customer(
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        phone=payload.phone.strip(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    
    db.add(customer)
    
    await db.commit()
    await db.refresh(customer)
    
    return customer

async def login_customer(db: AsyncSession, payload: CustomerLoginRequest) -> TokenResponse:
    
    normalized_email = payload.email.strip().lower()
    
    customer = await db.scalar(select(Customer).where(Customer.email == normalized_email))
    if customer is None or not verify_password(payload.password, customer.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not customer.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer account is deactivated.")

    #Single push device rule - overwrite token on login when provided
    if payload.push_token is not None:
        customer.push_token = payload.push_token.strip() or None
        await db.commit()

    return TokenResponse(
        access_token=create_access_token(str(customer.id), ActorRole.CUSTOMER),
        refresh_token=create_refresh_token(str(customer.id), ActorRole.CUSTOMER),
        role=ActorRole.CUSTOMER,
    )

async def login_staff(db: AsyncSession, payload: StaffLoginRequest) -> TokenResponse:
    normalized_email = payload.email.strip().lower()
    
    user = await db.scalar(select(User).where(User.email == normalized_email))

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee account is deactivated.")

    actor_role = ActorRole(user.role.value)
    
    return TokenResponse(
        access_token=create_access_token(str(user.id), actor_role),
        refresh_token=create_refresh_token(str(user.id), actor_role),
        role=actor_role,
    )

async def refresh_access_token(db: AsyncSession, refresh_token: str) -> TokenResponse:
    try:
        payload = decode_token(refresh_token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token.",) from exc

    if payload.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type.")

    try:
        actor_id = uuid.UUID(payload["sub"])
        actor_role = ActorRole(payload["role"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token payload.") from exc

    if actor_role == ActorRole.CUSTOMER:
        account = await db.get(Customer, actor_id)
        if account is None or not account.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found or inactive.")
        
        new_role = ActorRole.CUSTOMER
    else:
        account = await db.get(User, actor_id)
        if account is None or not account.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found or inactive.")
        new_role = ActorRole(account.role.value)

    return TokenResponse(
        access_token=create_access_token(str(actor_id), new_role),
        refresh_token=create_refresh_token(str(actor_id), new_role),
        role=new_role,
    )