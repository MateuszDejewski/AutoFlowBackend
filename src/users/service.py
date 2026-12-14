#Responsible for User operations, including employee creation, retrieval, updates, status management, and deletion

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import hash_password
from src.customers.models import Customer
from src.users.models import User, UserRole
from src.users.schemas import EmployeeCreateRequest, EmployeeUpdateRequest

async def create_employee(db: AsyncSession, payload: EmployeeCreateRequest) -> User:
    normalized_email = payload.email.strip().lower()
    existing = await db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An employee with this email already exists.")

    user = User(
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    return user

async def list_employees(db: AsyncSession, role: UserRole | None = None, is_active: bool | None = None) -> list[User]:
    stmt = select(User)
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)

    result = await db.scalars(stmt.order_by(User.last_name, User.first_name))

    return list(result.all())

async def update_employee(db: AsyncSession, target_user_id: uuid.UUID, payload: EmployeeUpdateRequest, acting_admin_id: uuid.UUID) -> User:
    user = await db.get(User, target_user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    if target_user_id == acting_admin_id:
        if payload.is_active is False:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate your own admin account.")
        if payload.role is not None and payload.role != UserRole.ADMIN:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot remove your own admin role.")

    if payload.email is not None:
        normalized_email = payload.email.strip().lower()
        if normalized_email != user.email:
            existing = await db.scalar(select(User).where(User.email == normalized_email, User.id != target_user_id))
            if existing is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An employee with this email already exists.")
            user.email = normalized_email

    if payload.first_name is not None:
        user.first_name = payload.first_name.strip()
    if payload.last_name is not None:
        user.last_name = payload.last_name.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active

    await db.commit()
    await db.refresh(user)

    return user

async def delete_employee(db: AsyncSession, target_user_id: uuid.UUID, acting_admin_id: uuid.UUID) -> None:
    if target_user_id == acting_admin_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot delete your own admin account.")

    user = await db.get(User, target_user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    try:
        await db.delete(user)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot delete employee with existing service orders or time entries. Deactivate the account instead.") from exc

async def set_employee_status(db: AsyncSession, target_user_id: uuid.UUID, is_active: bool, acting_admin_id: uuid.UUID) -> User:
    if target_user_id == acting_admin_id and not is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate your own admin account.")

    user = await db.get(User, target_user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")

    user.is_active = is_active
    await db.commit()
    await db.refresh(user)

    return user

async def set_customer_status(db: AsyncSession, customer_id: uuid.UUID, is_active: bool) -> Customer:
    customer = await db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    customer.is_active = is_active
    await db.commit()
    await db.refresh(customer)

    return customer