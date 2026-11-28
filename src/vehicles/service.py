#Responsible for Vehicle operations, including creation, retrieval, updates, inspection updates, and deletion

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AuthenticatedActor
from src.core.security import ActorRole
from src.vehicles.models import Vehicle
from src.vehicles.schemas import (
    VehicleCreateRequest,
    VehicleInspectionUpdateRequest,
    VehicleUpdateRequest,
)

async def create_vehicle(db: AsyncSession, customer_id: uuid.UUID, payload: VehicleCreateRequest) -> Vehicle:
    normalized_vin = payload.vin.strip().upper()
    existing = await db.scalar(select(Vehicle).where(Vehicle.vin == normalized_vin))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A vehicle with this VIN already exists.")

    vehicle = Vehicle(
        customer_id=customer_id,
        brand=payload.brand.strip(),
        model=payload.model.strip(),
        production_year=payload.production_year,
        vin=normalized_vin,
        registration_number=payload.registration_number.strip().upper(),
    )
    db.add(vehicle)
    await db.commit()
    await db.refresh(vehicle)

    return vehicle

async def list_vehicles(db: AsyncSession, actor: AuthenticatedActor, customer_id: uuid.UUID | None = None) -> list[Vehicle]:
    stmt = select(Vehicle)

    if actor.role == ActorRole.CUSTOMER:
        stmt = stmt.where(Vehicle.customer_id == actor.id)
    elif customer_id is not None:
        stmt = stmt.where(Vehicle.customer_id == customer_id)

    result = await db.scalars(stmt.order_by(Vehicle.brand, Vehicle.model))

    return list(result.all())

async def get_vehicle(db: AsyncSession, vehicle_id: uuid.UUID, actor: AuthenticatedActor) -> Vehicle:
    vehicle = await db.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")

    if actor.role == ActorRole.CUSTOMER and vehicle.customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this vehicle.")

    return vehicle

async def update_vehicle(db: AsyncSession, vehicle_id: uuid.UUID, actor: AuthenticatedActor, payload: VehicleUpdateRequest) -> Vehicle:
    vehicle = await db.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")

    if actor.role == ActorRole.CUSTOMER and vehicle.customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this vehicle.")

    if payload.vin is not None:
        normalized_vin = payload.vin.strip().upper()
        if normalized_vin != vehicle.vin:
            existing = await db.scalar(select(Vehicle).where(Vehicle.vin == normalized_vin))
            if existing is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A vehicle with this VIN already exists.")
            vehicle.vin = normalized_vin

    if payload.brand is not None:
        vehicle.brand = payload.brand.strip()
    if payload.model is not None:
        vehicle.model = payload.model.strip()
    if payload.production_year is not None:
        vehicle.production_year = payload.production_year
    if payload.registration_number is not None:
        vehicle.registration_number = payload.registration_number.strip().upper()

    await db.commit()
    await db.refresh(vehicle)

    return vehicle

async def update_vehicle_inspection(db: AsyncSession, vehicle_id: uuid.UUID, payload: VehicleInspectionUpdateRequest) -> Vehicle:
    vehicle = await db.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")

    if payload.mileage is not None:
        vehicle.mileage = payload.mileage
    if payload.next_inspection_date is not None:
        vehicle.next_inspection_date = payload.next_inspection_date

    await db.commit()
    await db.refresh(vehicle)

    return vehicle

async def delete_vehicle(db: AsyncSession, vehicle_id: uuid.UUID) -> None:
    vehicle = await db.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")

    try:
        await db.delete(vehicle)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot delete vehicle with existing appointments or service orders.") from exc