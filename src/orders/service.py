#Responsible for ServiceOrder and OrderPhoto operations, including retrieval, updates, task summaries, photo storage, and deletion

import datetime
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status, BackgroundTasks
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.appointments.models import Appointment
from src.auth.dependencies import AuthenticatedActor
from src.core.config import settings
from src.core.security import ActorRole
from src.orders.models import OrderPhoto, OrderStatus, ServiceOrder
from src.orders.schemas import MechanicTaskDashboardResponse, OrderUpdateRequest, ServiceOrderResponse
from src.users.models import User, UserRole
from src.vehicles.models import Vehicle
from src.notifications import service as notifications_service

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}

def order_details_query():
    #Eager-loads everything ServiceOrderResponse needs (photos and denormalized display fields)
    return select(ServiceOrder).options(
        selectinload(ServiceOrder.photos),
        selectinload(ServiceOrder.customer),
        selectinload(ServiceOrder.vehicle),
        selectinload(ServiceOrder.mechanic),
        selectinload(ServiceOrder.appointment).selectinload(Appointment.station),
    )

_order_query = order_details_query

async def _get_order_or_404(db: AsyncSession, order_id: uuid.UUID, reload: bool = False) -> ServiceOrder:
    stmt = _order_query().where(ServiceOrder.id == order_id)
    if reload:
        #Refresh relationships of an object already in the session (e.g. after mechanic_id changed)
        stmt = stmt.execution_options(populate_existing=True)
    order = await db.scalar(stmt)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service order not found.")

    return order

def _assert_order_read_access(order: ServiceOrder, actor: AuthenticatedActor) -> None:
    if actor.role == ActorRole.CUSTOMER and order.customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this service order.")
    if actor.role == ActorRole.MECHANIC and order.mechanic_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This service order is not assigned to you.")

async def list_orders(db: AsyncSession, actor: AuthenticatedActor, status_filter: OrderStatus | None = None, mechanic_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None, vehicle_id: uuid.UUID | None = None) -> list[ServiceOrder]:
    stmt = _order_query()

    if actor.role == ActorRole.CUSTOMER:
        stmt = stmt.where(ServiceOrder.customer_id == actor.id)
    elif actor.role == ActorRole.MECHANIC:
        stmt = stmt.where(ServiceOrder.mechanic_id == actor.id)
    else:
        if mechanic_id is not None:
            stmt = stmt.where(ServiceOrder.mechanic_id == mechanic_id)
        if customer_id is not None:
            stmt = stmt.where(ServiceOrder.customer_id == customer_id)

    if vehicle_id is not None:
        stmt = stmt.where(ServiceOrder.vehicle_id == vehicle_id)
    if status_filter is not None:
        stmt = stmt.where(ServiceOrder.status == status_filter)

    result = await db.scalars(stmt.order_by(ServiceOrder.created_at.desc()))

    return list(result.unique().all())

async def get_mechanic_tasks(db: AsyncSession, mechanic_id: uuid.UUID, status_filter: OrderStatus | None = None) -> MechanicTaskDashboardResponse:
    all_assigned = list((await db.scalars(_order_query().where(ServiceOrder.mechanic_id == mechanic_id).order_by(ServiceOrder.deadline.asc().nullslast(), ServiceOrder.created_at.asc()))).unique().all())

    active_orders = [o for o in all_assigned if o.status not in (OrderStatus.PICKED_UP, OrderStatus.CANCELLED)]
    in_progress_count = sum(1 for o in active_orders if o.status == OrderStatus.IN_PROGRESS)
    filtered = [o for o in all_assigned if status_filter is None or o.status == status_filter]

    return MechanicTaskDashboardResponse(
        total_tasks=len(active_orders),
        in_progress_count=in_progress_count,
        orders=[ServiceOrderResponse.model_validate(o) for o in filtered],
    )

async def get_order(db: AsyncSession, order_id: uuid.UUID, actor: AuthenticatedActor) -> ServiceOrder:
    order = await _get_order_or_404(db, order_id)
    _assert_order_read_access(order, actor)

    return order

async def list_vehicle_orders(db: AsyncSession, vehicle_id: uuid.UUID, actor: AuthenticatedActor) -> list[ServiceOrder]:
    vehicle = await db.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")

    if actor.role == ActorRole.CUSTOMER and vehicle.customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this vehicle.")

    result = await db.scalars(_order_query().where(ServiceOrder.vehicle_id == vehicle_id).order_by(ServiceOrder.created_at.desc()))

    return list(result.unique().all())

async def list_customer_orders(db: AsyncSession, customer_id: uuid.UUID, actor: AuthenticatedActor) -> list[ServiceOrder]:
    if actor.role == ActorRole.CUSTOMER and customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this customer's history.")

    result = await db.scalars(_order_query().where(ServiceOrder.customer_id == customer_id).order_by(ServiceOrder.created_at.desc()))

    return list(result.unique().all())

async def update_order(db: AsyncSession, order_id: uuid.UUID, actor: AuthenticatedActor, payload: OrderUpdateRequest, background_tasks: BackgroundTasks | None = None) -> ServiceOrder:
    order = await _get_order_or_404(db, order_id)
    previous_status = order.status

    if actor.role == ActorRole.MECHANIC:
        if order.mechanic_id != actor.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only update orders assigned to you.")
        restricted_fields = ("priority", "mechanic_id", "deadline", "description", "mileage_at_intake")
        if any(field in payload.model_fields_set for field in restricted_fields):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Mechanics can only update status and completion note.")

    if payload.status is not None and payload.status != order.status:
        if order.status == OrderStatus.CANCELLED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cancelled service orders cannot change status.")
        if payload.status == OrderStatus.CANCELLED:
            #Cancelling is a business decision (e.g. the customer resigned after rejecting the estimate)
            if actor.role not in (ActorRole.MANAGER, ActorRole.ADMIN):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only a manager can cancel a service order.")
            if order.status == OrderStatus.PICKED_UP:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Picked-up service orders cannot be cancelled.")

    if "mechanic_id" in payload.model_fields_set:
        if payload.mechanic_id is not None:
            mechanic = await db.get(User, payload.mechanic_id)
            if mechanic is None or not mechanic.is_active or mechanic.role != UserRole.MECHANIC:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selected user is not an active mechanic.")
        order.mechanic_id = payload.mechanic_id

    if payload.priority is not None:
        order.priority = payload.priority
    if "deadline" in payload.model_fields_set:
        order.deadline = payload.deadline
    if payload.description is not None:
        order.description = payload.description.strip()
    if payload.mileage_at_intake is not None:
        order.mileage_at_intake = payload.mileage_at_intake
    if "completion_note" in payload.model_fields_set:
        order.completion_note = payload.completion_note.strip() if payload.completion_note else None

    if payload.status is not None:
        order.status = payload.status
        if payload.status in (OrderStatus.READY, OrderStatus.PICKED_UP):
            if order.completed_at is None:
                order.completed_at = datetime.datetime.now(datetime.timezone.utc)
        else:
            order.completed_at = None

    await db.commit()

    if background_tasks is not None and payload.status is not None and payload.status != previous_status:
        background_tasks.add_task(notifications_service.notify_order_status_changed, order.id, order.status)

    return await _get_order_or_404(db, order_id, reload=True)

async def delete_order(db: AsyncSession, order_id: uuid.UUID) -> None:
    order = await _get_order_or_404(db, order_id)
    photo_paths = [Path(photo.file_path) for photo in order.photos]

    try:
        await db.delete(order)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot delete service order with linked parts, time entries, estimates, or payments.") from exc

    for path in photo_paths:
        if path.exists():
            path.unlink()

async def upload_order_photo(db: AsyncSession, order_id: uuid.UUID, actor: AuthenticatedActor, file: UploadFile) -> OrderPhoto:
    order = await _get_order_or_404(db, order_id)
    if actor.role == ActorRole.MECHANIC and order.mechanic_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only upload photos to orders assigned to you.")

    extension = ALLOWED_IMAGE_TYPES.get(file.content_type or "")
    if extension is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported image format. Allowed formats: JPEG, PNG, WEBP.")

    content = await file.read()
    max_bytes = settings.max_photo_size_mb * 1024 * 1024
    if not content or len(content) > max_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Image size must be between 1 byte and {settings.max_photo_size_mb} MB.")

    target_dir = Path(settings.upload_dir) / "orders" / str(order.id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{uuid.uuid4()}{extension}"
    target_path.write_bytes(content)

    photo = OrderPhoto(
        order_id=order.id,
        file_path=target_path.as_posix(),
    )
    db.add(photo)
    
    await db.commit()
    await db.refresh(photo)

    return photo

async def get_order_photo_path(db: AsyncSession, order_id: uuid.UUID, photo_id: uuid.UUID, actor: AuthenticatedActor) -> Path:
    order = await _get_order_or_404(db, order_id)
    _assert_order_read_access(order, actor)

    photo = await db.scalar(select(OrderPhoto).where(OrderPhoto.id == photo_id, OrderPhoto.order_id == order_id))
    if photo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order photo not found.")

    file_path = Path(photo.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo file is missing from storage.")

    return file_path

async def delete_order_photo(db: AsyncSession, order_id: uuid.UUID, photo_id: uuid.UUID, actor: AuthenticatedActor) -> None:
    order = await _get_order_or_404(db, order_id)
    if actor.role == ActorRole.MECHANIC and order.mechanic_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only delete photos from orders assigned to you.")

    photo = await db.scalar(select(OrderPhoto).where(OrderPhoto.id == photo_id, OrderPhoto.order_id == order_id))
    if photo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order photo not found.")

    file_path = Path(photo.file_path)
    if photo in order.photos:
        order.photos.remove(photo)
    else:
        await db.delete(photo)
    await db.commit()

    if file_path.exists():
        file_path.unlink()