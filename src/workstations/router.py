#Responsible for routing Workstation endpoints, including creation, listing, updates, and deletion

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import require_roles
from src.core.security import ActorRole
from src.db.session import get_db
from src.workstations import service
from src.workstations.schemas import (
    WorkStationCreateRequest,
    WorkStationResponse,
    WorkStationUpdateRequest,
)

router = APIRouter(prefix="/api/v1/workstations", tags=["Workstations"])
admin_only = Depends(require_roles(ActorRole.ADMIN))
staff_only = Depends(require_roles(ActorRole.ADMIN, ActorRole.MANAGER, ActorRole.MECHANIC))

@router.post("", response_model=WorkStationResponse, status_code=status.HTTP_201_CREATED, dependencies=[admin_only])
async def create_workstation(payload: WorkStationCreateRequest, db: AsyncSession = Depends(get_db)) -> WorkStationResponse:
    station = await service.create_workstation(db, payload)

    return WorkStationResponse.model_validate(station)

@router.get("", response_model=list[WorkStationResponse], dependencies=[staff_only])
async def list_workstations(db: AsyncSession = Depends(get_db)) -> list[WorkStationResponse]:
    stations = await service.list_workstations(db)

    return [WorkStationResponse.model_validate(s) for s in stations]

@router.patch("/{station_id}", response_model=WorkStationResponse, dependencies=[admin_only])
async def update_workstation(station_id: uuid.UUID, payload: WorkStationUpdateRequest, db: AsyncSession = Depends(get_db)) -> WorkStationResponse:
    station = await service.update_workstation(
        db=db,
        station_id=station_id,
        payload=payload,
    )

    return WorkStationResponse.model_validate(station)

@router.delete("/{station_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_workstation(station_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_workstation(db, station_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)