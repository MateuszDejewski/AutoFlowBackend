#Responsible for routing Part and OrderPart endpoints, including catalog CRUD, summaries, usage history, and issuing parts to orders

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AuthenticatedActor, get_current_actor, require_roles
from src.core.security import ActorRole
from src.db.session import get_db
from src.inventory import service
from src.inventory.schemas import (
    InventorySummaryResponse,
    OrderPartCreateRequest,
    OrderPartResponse,
    PartCreateRequest,
    PartResponse,
    PartUpdateRequest,
)

router = APIRouter(prefix="/api/v1", tags=["Parts Inventory"])
admin_only = Depends(require_roles(ActorRole.ADMIN))
manager_or_admin = Depends(require_roles(ActorRole.MANAGER, ActorRole.ADMIN))
staff_roles = require_roles(ActorRole.MECHANIC, ActorRole.MANAGER, ActorRole.ADMIN)

@router.post("/parts", response_model=PartResponse, status_code=status.HTTP_201_CREATED, dependencies=[manager_or_admin])
async def create_part(payload: PartCreateRequest, db: AsyncSession = Depends(get_db)) -> PartResponse:
    part = await service.create_part(db, payload)

    return PartResponse.model_validate(part)

@router.get("/parts", response_model=list[PartResponse], dependencies=[Depends(staff_roles)])
async def list_parts(query: str | None = Query(default=None, description="Search by part name or part number"), db: AsyncSession = Depends(get_db)) -> list[PartResponse]:
    parts = await service.list_parts(db, query)

    return [PartResponse.model_validate(p) for p in parts]

@router.get("/parts/summary", response_model=InventorySummaryResponse, dependencies=[manager_or_admin])
async def get_inventory_summary(db: AsyncSession = Depends(get_db)) -> InventorySummaryResponse:
    return await service.get_inventory_summary(db)

@router.get("/parts/usage-history", response_model=list[OrderPartResponse], dependencies=[manager_or_admin])
async def list_usage_history(part_id: uuid.UUID | None = Query(default=None), order_id: uuid.UUID | None = Query(default=None), db: AsyncSession = Depends(get_db)) -> list[OrderPartResponse]:
    return await service.list_usage_history(
        db=db,
        part_id=part_id,
        order_id=order_id,
    )

@router.patch("/parts/{part_id}", response_model=PartResponse, dependencies=[manager_or_admin])
async def update_part(part_id: uuid.UUID, payload: PartUpdateRequest, db: AsyncSession = Depends(get_db)) -> PartResponse:
    part = await service.update_part(
        db=db,
        part_id=part_id,
        payload=payload,
    )

    return PartResponse.model_validate(part)

@router.delete("/parts/{part_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_part(part_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_part(db, part_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.post("/orders/{order_id}/parts", response_model=OrderPartResponse, status_code=status.HTTP_201_CREATED)
async def issue_part_to_order(order_id: uuid.UUID, payload: OrderPartCreateRequest, actor: AuthenticatedActor = Depends(staff_roles), db: AsyncSession = Depends(get_db)) -> OrderPartResponse:
    return await service.issue_part_to_order(
        db=db,
        order_id=order_id,
        actor=actor,
        payload=payload,
    )

@router.get("/orders/{order_id}/parts", response_model=list[OrderPartResponse])
async def list_order_parts(order_id: uuid.UUID, actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> list[OrderPartResponse]:
    return await service.list_order_parts(
        db=db,
        order_id=order_id,
        actor=actor,
    )

@router.delete("/orders/{order_id}/parts/{order_part_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_order_part(order_id: uuid.UUID, order_part_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_order_part(
        db=db,
        order_id=order_id,
        order_part_id=order_part_id,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)