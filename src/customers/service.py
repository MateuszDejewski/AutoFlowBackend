#Responsible for Customer operations, including profile retrieval, updates, staff search, and deletion

import uuid

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.customers.models import Customer
from src.customers.schemas import (
    CustomerAdminUpdateRequest,
    CustomerProfileUpdateRequest,
)
from src.vehicles.models import Vehicle

async def get_customer_profile(db: AsyncSession, customer_id: uuid.UUID) -> Customer:
    stmt = select(Customer).where(Customer.id == customer_id).options(selectinload(Customer.vehicles))
    customer = await db.scalar(stmt)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    return customer

async def update_customer_profile(db: AsyncSession, customer_id: uuid.UUID, payload: CustomerProfileUpdateRequest) -> Customer:
    customer = await db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    if payload.first_name is not None:
        customer.first_name = payload.first_name.strip()
    if payload.last_name is not None:
        customer.last_name = payload.last_name.strip()
    if payload.phone is not None:
        customer.phone = payload.phone.strip()

    await db.commit()
    await db.refresh(customer)

    return customer

async def update_customer_by_admin(db: AsyncSession, customer_id: uuid.UUID, payload: CustomerAdminUpdateRequest) -> Customer:
    customer = await db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    if payload.email is not None:
        normalized_email = payload.email.strip().lower()
        if normalized_email != customer.email:
            existing = await db.scalar(select(Customer).where(Customer.email == normalized_email, Customer.id != customer_id))
            if existing is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A customer with this email already exists.")
            customer.email = normalized_email

    if payload.first_name is not None:
        customer.first_name = payload.first_name.strip()
    if payload.last_name is not None:
        customer.last_name = payload.last_name.strip()
    if payload.phone is not None:
        customer.phone = payload.phone.strip()
    if payload.is_active is not None:
        customer.is_active = payload.is_active

    await db.commit()
    await db.refresh(customer)

    return customer

async def delete_customer(db: AsyncSession, customer_id: uuid.UUID) -> None:
    customer = await db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    try:
        await db.delete(customer)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot delete customer with existing vehicles or service records. Deactivate the account instead.") from exc

async def search_customers(db: AsyncSession, query: str | None) -> list[Customer]:
    stmt = select(Customer).options(selectinload(Customer.vehicles))

    if query is not None and query.strip():
        pattern = f"%{query.strip()}%"
        stmt = (
            stmt.outerjoin(Vehicle, Vehicle.customer_id == Customer.id)
            .where(
                or_(
                    Customer.last_name.ilike(pattern),
                    Customer.phone.ilike(pattern),
                    Vehicle.registration_number.ilike(pattern),
                )
            )
            .distinct()
        )

    stmt = stmt.order_by(Customer.last_name, Customer.first_name)
    result = await db.scalars(stmt)

    return list(result.unique().all())