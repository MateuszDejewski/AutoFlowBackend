#Responsible for routing TimeEntry endpoints, including start/stop timers, retrieval, manual updates, summaries, and deletion

import datetime
import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AuthenticatedActor, require_roles
from src.core.security import ActorRole
from src.db.session import get_db
from src.time_tracking import service
from src.time_tracking.schemas import (
    MechanicTimeSummaryResponse,
    OrderTimeSummaryResponse,
    TimeEntryResponse,
    TimeEntryStartRequest,
    TimeEntryUpdateRequest,
)

router = APIRouter(prefix="/api/v1/time-entries", tags=["Time Tracking"])
admin_only = Depends(require_roles(ActorRole.ADMIN))
manager_or_admin = Depends(require_roles(ActorRole.MANAGER, ActorRole.ADMIN))
staff_roles = require_roles(ActorRole.MECHANIC, ActorRole.MANAGER, ActorRole.ADMIN)

@router.post("/start", response_model=TimeEntryResponse, status_code=status.HTTP_201_CREATED)
async def start_timer(payload: TimeEntryStartRequest, actor: AuthenticatedActor = Depends(require_roles(ActorRole.MECHANIC)), db: AsyncSession = Depends(get_db)) -> TimeEntryResponse:
    return await service.start_timer(
        db=db,
        mechanic_id=actor.id,
        order_id=payload.order_id,
    )

@router.post("/stop", response_model=TimeEntryResponse)
async def stop_timer(actor: AuthenticatedActor = Depends(require_roles(ActorRole.MECHANIC)), db: AsyncSession = Depends(get_db)) -> TimeEntryResponse:
    return await service.stop_timer(db, actor.id)

@router.get("/active", response_model=TimeEntryResponse | None)
async def get_active_timer(actor: AuthenticatedActor = Depends(require_roles(ActorRole.MECHANIC)), db: AsyncSession = Depends(get_db)) -> TimeEntryResponse | None:
    return await service.get_active_timer(db, actor.id)

@router.get("", response_model=list[TimeEntryResponse])
async def list_time_entries(user_id: uuid.UUID | None = Query(default=None), order_id: uuid.UUID | None = Query(default=None), date_from: datetime.date | None = Query(default=None), date_to: datetime.date | None = Query(default=None), actor: AuthenticatedActor = Depends(staff_roles), db: AsyncSession = Depends(get_db)) -> list[TimeEntryResponse]:
    return await service.list_time_entries(
        db=db,
        actor=actor,
        user_id=user_id,
        order_id=order_id,
        date_from=date_from,
        date_to=date_to,
    )

@router.get("/summary/by-order", response_model=list[OrderTimeSummaryResponse], dependencies=[manager_or_admin])
async def summarize_by_order(order_id: uuid.UUID | None = Query(default=None), db: AsyncSession = Depends(get_db)) -> list[OrderTimeSummaryResponse]:
    return await service.summarize_by_order(db, order_id)

@router.get("/summary/by-mechanic", response_model=list[MechanicTimeSummaryResponse], dependencies=[manager_or_admin])
async def summarize_by_mechanic(user_id: uuid.UUID | None = Query(default=None), date_from: datetime.date | None = Query(default=None), date_to: datetime.date | None = Query(default=None), db: AsyncSession = Depends(get_db)) -> list[MechanicTimeSummaryResponse]:
    return await service.summarize_by_mechanic(
        db=db,
        user_id=user_id,
        date_from=date_from,
        date_to=date_to,
    )

@router.patch("/{entry_id}", response_model=TimeEntryResponse, dependencies=[manager_or_admin])
async def update_time_entry(entry_id: uuid.UUID, payload: TimeEntryUpdateRequest, db: AsyncSession = Depends(get_db)) -> TimeEntryResponse:
    return await service.update_time_entry(
        db=db,
        entry_id=entry_id,
        payload=payload,
    )

@router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_time_entry(entry_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_time_entry(db, entry_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)