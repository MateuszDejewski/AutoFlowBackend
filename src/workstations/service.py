#Responsible for WorkStation operations, including creation, retrieval, updates, and deletion

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.workstations.models import WorkStation
from src.workstations.schemas import WorkStationCreateRequest, WorkStationUpdateRequest

async def create_workstation(db: AsyncSession, payload: WorkStationCreateRequest) -> WorkStation:
    clean_name = payload.name.strip()
    existing = await db.scalar(select(WorkStation).where(func.lower(WorkStation.name) == clean_name.lower()))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A workstation with this name already exists.")

    station = WorkStation(name=clean_name)
    db.add(station)
    await db.commit()
    await db.refresh(station)

    return station

async def list_workstations(db: AsyncSession) -> list[WorkStation]:
    result = await db.scalars(select(WorkStation).order_by(WorkStation.name))

    return list(result.all())

async def update_workstation(db: AsyncSession, station_id: uuid.UUID, payload: WorkStationUpdateRequest) -> WorkStation:
    station = await db.get(WorkStation, station_id)
    if station is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workstation not found.")

    clean_name = payload.name.strip()
    existing = await db.scalar(select(WorkStation).where(func.lower(WorkStation.name) == clean_name.lower(), WorkStation.id != station_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A workstation with this name already exists.")

    station.name = clean_name
    await db.commit()
    await db.refresh(station)

    return station

async def delete_workstation(db: AsyncSession, station_id: uuid.UUID) -> None:
    station = await db.get(WorkStation, station_id)
    if station is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workstation not found.")

    try:
        await db.delete(station)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot delete workstation with existing appointments.") from exc