#Responsible for routing ServiceOrder and OrderPhoto endpoints, including retrieval, task lists, updates, photo uploads, and deletion

import uuid

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status, BackgroundTasks
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AuthenticatedActor, get_current_actor, require_roles
from src.core.security import ActorRole
from src.db.session import get_db
from src.orders import service
from src.orders.models import OrderStatus
from src.orders.schemas import (
    MechanicTaskDashboardResponse,
    OrderPhotoResponse,
    OrderUpdateRequest,
    ServiceOrderResponse,
)

router = APIRouter(prefix="/api/v1/orders", tags=["Service Orders"])
admin_only = Depends(require_roles(ActorRole.ADMIN))
staff_roles = require_roles(ActorRole.MECHANIC, ActorRole.MANAGER, ActorRole.ADMIN)

@router.get("", response_model=list[ServiceOrderResponse])
async def list_orders(status_filter: OrderStatus | None = Query(default=None, alias="status"), mechanic_id: uuid.UUID | None = Query(default=None), customer_id: uuid.UUID | None = Query(default=None), vehicle_id: uuid.UUID | None = Query(default=None), actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> list[ServiceOrderResponse]:
    orders = await service.list_orders(
        db=db,
        actor=actor,
        status_filter=status_filter,
        mechanic_id=mechanic_id,
        customer_id=customer_id,
        vehicle_id=vehicle_id,
    )

    return [ServiceOrderResponse.model_validate(o) for o in orders]

@router.get("/my-tasks", response_model=MechanicTaskDashboardResponse)
async def get_my_tasks(status_filter: OrderStatus | None = Query(default=None, alias="status"), actor: AuthenticatedActor = Depends(require_roles(ActorRole.MECHANIC)), db: AsyncSession = Depends(get_db)) -> MechanicTaskDashboardResponse:
    return await service.get_mechanic_tasks(
        db=db,
        mechanic_id=actor.id,
        status_filter=status_filter,
    )

@router.get("/{order_id}", response_model=ServiceOrderResponse)
async def get_order(order_id: uuid.UUID, actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> ServiceOrderResponse:
    order = await service.get_order(
        db=db,
        order_id=order_id,
        actor=actor,
    )

    return ServiceOrderResponse.model_validate(order)

@router.patch("/{order_id}", response_model=ServiceOrderResponse)
async def update_order(order_id: uuid.UUID, payload: OrderUpdateRequest, background_tasks: BackgroundTasks, actor: AuthenticatedActor = Depends(staff_roles), db: AsyncSession = Depends(get_db)) -> ServiceOrderResponse:
    order = await service.update_order(
        db=db,
        order_id=order_id,
        actor=actor,
        payload=payload,
        background_tasks=background_tasks,
    )

    return ServiceOrderResponse.model_validate(order)

@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_order(order_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_order(db, order_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.post("/{order_id}/photos", response_model=OrderPhotoResponse, status_code=status.HTTP_201_CREATED)
async def upload_order_photo(order_id: uuid.UUID, file: UploadFile = File(...), actor: AuthenticatedActor = Depends(staff_roles), db: AsyncSession = Depends(get_db)) -> OrderPhotoResponse:
    photo = await service.upload_order_photo(
        db=db,
        order_id=order_id,
        actor=actor,
        file=file,
    )

    return OrderPhotoResponse.model_validate(photo)

@router.get("/{order_id}/photos/{photo_id}/file")
async def download_order_photo(order_id: uuid.UUID, photo_id: uuid.UUID, actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> FileResponse:
    file_path = await service.get_order_photo_path(
        db=db,
        order_id=order_id,
        photo_id=photo_id,
        actor=actor,
    )

    return FileResponse(path=file_path)

@router.delete("/{order_id}/photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_order_photo(order_id: uuid.UUID, photo_id: uuid.UUID, actor: AuthenticatedActor = Depends(staff_roles), db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_order_photo(
        db=db,
        order_id=order_id,
        photo_id=photo_id,
        actor=actor,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)