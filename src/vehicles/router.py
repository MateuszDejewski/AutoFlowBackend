#Responsible for routing Vehicle endpoints, including creation, retrieval, updates, inspection updates, service history, and deletion

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AuthenticatedActor, get_current_actor, require_roles
from src.core.security import ActorRole
from src.db.session import get_db
from src.orders import service as orders_service
from src.orders.schemas import ServiceOrderResponse
from src.vehicles import service
from src.vehicles.schemas import (
    VehicleCreateRequest,
    VehicleInspectionUpdateRequest,
    VehicleResponse,
    VehicleUpdateRequest,
)

router = APIRouter(prefix="/api/v1/vehicles", tags=["Vehicles"])
admin_only = Depends(require_roles(ActorRole.ADMIN))
staff_roles = require_roles(ActorRole.MECHANIC, ActorRole.MANAGER, ActorRole.ADMIN)
customer_or_admin = require_roles(ActorRole.CUSTOMER, ActorRole.ADMIN)

@router.post("", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED)
async def create_vehicle(payload: VehicleCreateRequest, actor: AuthenticatedActor = Depends(require_roles(ActorRole.CUSTOMER)), db: AsyncSession = Depends(get_db)) -> VehicleResponse:
    vehicle = await service.create_vehicle(
        db=db,
        customer_id=actor.id,
        payload=payload,
    )

    return VehicleResponse.model_validate(vehicle)

@router.get("", response_model=list[VehicleResponse])
async def list_vehicles(customer_id: uuid.UUID | None = Query(default=None, description="Optional customer filter for staff"), actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> list[VehicleResponse]:
    vehicles = await service.list_vehicles(
        db=db,
        actor=actor,
        customer_id=customer_id,
    )

    return [VehicleResponse.model_validate(v) for v in vehicles]

@router.get("/{vehicle_id}", response_model=VehicleResponse)
async def get_vehicle(vehicle_id: uuid.UUID, actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> VehicleResponse:
    vehicle = await service.get_vehicle(
        db=db,
        vehicle_id=vehicle_id,
        actor=actor,
    )

    return VehicleResponse.model_validate(vehicle)

@router.get("/{vehicle_id}/orders", response_model=list[ServiceOrderResponse])
async def list_vehicle_service_history(vehicle_id: uuid.UUID, actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> list[ServiceOrderResponse]:
    orders = await orders_service.list_vehicle_orders(
        db=db,
        vehicle_id=vehicle_id,
        actor=actor,
    )

    return [ServiceOrderResponse.model_validate(o) for o in orders]

@router.patch("/{vehicle_id}", response_model=VehicleResponse)
async def update_vehicle(vehicle_id: uuid.UUID, payload: VehicleUpdateRequest, actor: AuthenticatedActor = Depends(customer_or_admin), db: AsyncSession = Depends(get_db)) -> VehicleResponse:
    vehicle = await service.update_vehicle(
        db=db,
        vehicle_id=vehicle_id,
        actor=actor,
        payload=payload,
    )

    return VehicleResponse.model_validate(vehicle)

@router.patch("/{vehicle_id}/inspection", response_model=VehicleResponse)
async def update_vehicle_inspection(vehicle_id: uuid.UUID, payload: VehicleInspectionUpdateRequest, actor: AuthenticatedActor = Depends(staff_roles), db: AsyncSession = Depends(get_db)) -> VehicleResponse:
    vehicle = await service.update_vehicle_inspection(
        db=db,
        vehicle_id=vehicle_id,
        payload=payload,
    )

    return VehicleResponse.model_validate(vehicle)

@router.delete("/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_vehicle(vehicle_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_vehicle(db, vehicle_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)