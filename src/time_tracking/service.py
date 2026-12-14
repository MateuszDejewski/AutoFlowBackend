#Responsible for TimeEntry operations, including start/stop timers, retrieval, manual adjustments, summaries, and deletion

import datetime
import uuid
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.auth.dependencies import AuthenticatedActor
from src.core.config import settings
from src.core.security import ActorRole
from src.orders.models import OrderStatus, ServiceOrder
from src.time_tracking.models import TimeEntry
from src.time_tracking.schemas import (
    MechanicTimeSummaryResponse,
    OrderTimeSummaryResponse,
    TimeEntryResponse,
    TimeEntryUpdateRequest,
)

def _ensure_aware(dt: datetime.datetime) -> datetime.datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ZoneInfo(settings.workshop_timezone)).astimezone(datetime.timezone.utc)

    return dt.astimezone(datetime.timezone.utc)

def _to_time_entry_response(entry: TimeEntry) -> TimeEntryResponse:
    duration_minutes = int((entry.end_time - entry.start_time).total_seconds() // 60) if entry.end_time is not None else None

    return TimeEntryResponse(
        id=entry.id,
        user_id=entry.user_id,
        order_id=entry.order_id,
        start_time=entry.start_time,
        end_time=entry.end_time,
        duration_minutes=duration_minutes,
    )

async def start_timer(db: AsyncSession, mechanic_id: uuid.UUID, order_id: uuid.UUID) -> TimeEntryResponse:
    order = await db.get(ServiceOrder, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service order not found.")
    if order.mechanic_id != mechanic_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only track time on orders assigned to you.")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot track time on a cancelled service order.")

    active = await db.scalar(select(TimeEntry).where(TimeEntry.user_id == mechanic_id, TimeEntry.end_time.is_(None)))
    if active is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You already have an active timer running.")

    entry = TimeEntry(
        user_id=mechanic_id,
        order_id=order.id,
        start_time=datetime.datetime.now(datetime.timezone.utc),
    )
    db.add(entry)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You already have an active timer running.") from exc

    await db.refresh(entry)

    return _to_time_entry_response(entry)

async def stop_timer(db: AsyncSession, mechanic_id: uuid.UUID) -> TimeEntryResponse:
    active = await db.scalar(select(TimeEntry).where(TimeEntry.user_id == mechanic_id, TimeEntry.end_time.is_(None)))
    if active is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active timer found.")

    active.end_time = datetime.datetime.now(datetime.timezone.utc)
    
    await db.commit()
    await db.refresh(active)

    return _to_time_entry_response(active)

async def get_active_timer(db: AsyncSession, mechanic_id: uuid.UUID) -> TimeEntryResponse | None:
    active = await db.scalar(select(TimeEntry).where(TimeEntry.user_id == mechanic_id, TimeEntry.end_time.is_(None)))
    if active is None:
        return None

    return _to_time_entry_response(active)

async def list_time_entries(db: AsyncSession, actor: AuthenticatedActor, user_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None, date_from: datetime.date | None = None, date_to: datetime.date | None = None) -> list[TimeEntryResponse]:
    stmt = select(TimeEntry)

    if actor.role == ActorRole.MECHANIC:
        stmt = stmt.where(TimeEntry.user_id == actor.id)
    elif user_id is not None:
        stmt = stmt.where(TimeEntry.user_id == user_id)

    if order_id is not None:
        stmt = stmt.where(TimeEntry.order_id == order_id)

    tz = ZoneInfo(settings.workshop_timezone)
    if date_from is not None:
        start_utc = datetime.datetime(date_from.year, date_from.month, date_from.day, 0, 0, tzinfo=tz).astimezone(datetime.timezone.utc)
        stmt = stmt.where(TimeEntry.start_time >= start_utc)
    if date_to is not None:
        end_utc = (datetime.datetime(date_to.year, date_to.month, date_to.day, 0, 0, tzinfo=tz) + datetime.timedelta(days=1)).astimezone(datetime.timezone.utc)
        stmt = stmt.where(TimeEntry.start_time < end_utc)

    entries = list((await db.scalars(stmt.order_by(TimeEntry.start_time.desc()))).all())

    return [_to_time_entry_response(e) for e in entries]

async def update_time_entry(db: AsyncSession, entry_id: uuid.UUID, payload: TimeEntryUpdateRequest) -> TimeEntryResponse:
    entry = await db.get(TimeEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Time entry not found.")

    new_start = _ensure_aware(payload.start_time) if payload.start_time is not None else entry.start_time
    new_end = entry.end_time
    if "end_time" in payload.model_fields_set:
        new_end = _ensure_aware(payload.end_time) if payload.end_time is not None else None

    if new_end is not None and new_end <= new_start:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="End time must be after start time.")

    entry.start_time = new_start
    entry.end_time = new_end
    
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This mechanic already has another active timer.") from exc

    await db.refresh(entry)

    return _to_time_entry_response(entry)

async def delete_time_entry(db: AsyncSession, entry_id: uuid.UUID) -> None:
    entry = await db.get(TimeEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Time entry not found.")

    await db.delete(entry)
    await db.commit()

async def summarize_by_order(db: AsyncSession, order_id: uuid.UUID | None = None) -> list[OrderTimeSummaryResponse]:
    stmt = select(TimeEntry).options(selectinload(TimeEntry.order))
    if order_id is not None:
        stmt = stmt.where(TimeEntry.order_id == order_id)

    entries = list((await db.scalars(stmt)).all())
    grouped: dict[uuid.UUID, dict] = {}

    for entry in entries:
        bucket = grouped.setdefault(
            entry.order_id,
            {
                "order_number": entry.order.order_number,
                "completed_count": 0,
                "total_seconds": 0.0,
                "has_active": False,
            },
        )
        if entry.end_time is None:
            bucket["has_active"] = True
        else:
            bucket["completed_count"] += 1
            bucket["total_seconds"] += (entry.end_time - entry.start_time).total_seconds()

    return [
        OrderTimeSummaryResponse(
            order_id=oid,
            order_number=data["order_number"],
            completed_entries_count=data["completed_count"],
            total_minutes=int(data["total_seconds"] // 60),
            has_active_timer=data["has_active"],
        )
        for oid, data in grouped.items()
    ]

async def summarize_by_mechanic(db: AsyncSession, user_id: uuid.UUID | None = None, date_from: datetime.date | None = None, date_to: datetime.date | None = None) -> list[MechanicTimeSummaryResponse]:
    stmt = select(TimeEntry).options(selectinload(TimeEntry.user))
    if user_id is not None:
        stmt = stmt.where(TimeEntry.user_id == user_id)

    tz = ZoneInfo(settings.workshop_timezone)
    if date_from is not None:
        start_utc = datetime.datetime(date_from.year, date_from.month, date_from.day, 0, 0, tzinfo=tz).astimezone(datetime.timezone.utc)
        stmt = stmt.where(TimeEntry.start_time >= start_utc)
    if date_to is not None:
        end_utc = (datetime.datetime(date_to.year, date_to.month, date_to.day, 0, 0, tzinfo=tz) + datetime.timedelta(days=1)).astimezone(datetime.timezone.utc)
        stmt = stmt.where(TimeEntry.start_time < end_utc)

    entries = list((await db.scalars(stmt)).all())
    grouped: dict[uuid.UUID, dict] = {}

    for entry in entries:
        bucket = grouped.setdefault(
            entry.user_id,
            {
                "first_name": entry.user.first_name,
                "last_name": entry.user.last_name,
                "completed_count": 0,
                "total_seconds": 0.0,
                "has_active": False,
            },
        )
        if entry.end_time is None:
            bucket["has_active"] = True
        else:
            bucket["completed_count"] += 1
            bucket["total_seconds"] += (entry.end_time - entry.start_time).total_seconds()

    return [
        MechanicTimeSummaryResponse(
            user_id=uid,
            first_name=data["first_name"],
            last_name=data["last_name"],
            completed_entries_count=data["completed_count"],
            total_minutes=int(data["total_seconds"] // 60),
            has_active_timer=data["has_active"],
        )
        for uid, data in grouped.items()
    ]