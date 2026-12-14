#Responsible for Part and OrderPart operations, including catalog CRUD, atomic stock deduction, usage history, and deletion

import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.auth.dependencies import AuthenticatedActor
from src.billing.models import Estimate, EstimateStatus
from src.core.security import ActorRole
from src.inventory.models import OrderPart, Part
from src.inventory.schemas import (
    InventorySummaryResponse,
    OrderPartCreateRequest,
    OrderPartResponse,
    PartCreateRequest,
    PartUpdateRequest,
)
from src.orders.models import OrderStatus, ServiceOrder

def _to_order_part_response(order_part: OrderPart) -> OrderPartResponse:
    line_total = (order_part.unit_price * order_part.quantity).quantize(Decimal("0.01"))

    return OrderPartResponse(
        id=order_part.id,
        order_id=order_part.order_id,
        part_id=order_part.part_id,
        part_name=order_part.part.name,
        part_number=order_part.part.part_number,
        quantity=order_part.quantity,
        unit_price=order_part.unit_price,
        line_total=line_total,
        created_at=order_part.created_at,
    )

async def _sync_draft_estimate_parts_cost(db: AsyncSession, order_id: uuid.UUID) -> None:
    estimate = await db.scalar(select(Estimate).where(Estimate.order_id == order_id))
    if estimate is None or estimate.status != EstimateStatus.DRAFT:
        return

    parts_sum = await db.scalar(select(func.coalesce(func.sum(OrderPart.quantity * OrderPart.unit_price), 0)).where(OrderPart.order_id == order_id))
    estimate.parts_cost = Decimal(parts_sum).quantize(Decimal("0.01")) # pyright: ignore[reportArgumentType]
    estimate.total = (estimate.labor_cost + estimate.parts_cost).quantize(Decimal("0.01"))

async def create_part(db: AsyncSession, payload: PartCreateRequest) -> Part:
    clean_number = payload.part_number.strip().upper()
    existing = await db.scalar(select(Part).where(func.upper(Part.part_number) == clean_number))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A part with this part number already exists.")

    part = Part(
        name=payload.name.strip(),
        part_number=clean_number,
        stock_quantity=payload.stock_quantity,
        unit_price=payload.unit_price.quantize(Decimal("0.01")),
    )
    db.add(part)
    
    await db.commit()
    await db.refresh(part)

    return part

async def list_parts(db: AsyncSession, query: str | None = None) -> list[Part]:
    stmt = select(Part)

    if query is not None and query.strip():
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(or_(Part.name.ilike(pattern), Part.part_number.ilike(pattern)))

    result = await db.scalars(stmt.order_by(Part.name.asc()))

    return list(result.all())

async def get_inventory_summary(db: AsyncSession) -> InventorySummaryResponse:
    catalog_count = await db.scalar(select(func.count(Part.id))) or 0
    total_units = await db.scalar(select(func.coalesce(func.sum(Part.stock_quantity), 0))) or 0
    usage_count = await db.scalar(select(func.count(OrderPart.id))) or 0

    return InventorySummaryResponse(
        catalog_items_count=int(catalog_count),
        total_units_in_stock=int(total_units),
        usage_entries_count=int(usage_count),
    )

async def update_part(db: AsyncSession, part_id: uuid.UUID, payload: PartUpdateRequest) -> Part:
    part = await db.get(Part, part_id)
    if part is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Part not found.")

    if payload.part_number is not None:
        clean_number = payload.part_number.strip().upper()
        if clean_number != part.part_number:
            existing = await db.scalar(select(Part).where(func.upper(Part.part_number) == clean_number, Part.id != part_id))
            if existing is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A part with this part number already exists.")
            part.part_number = clean_number

    if payload.name is not None:
        part.name = payload.name.strip()
    if payload.stock_quantity is not None:
        part.stock_quantity = payload.stock_quantity
    if payload.unit_price is not None:
        part.unit_price = payload.unit_price.quantize(Decimal("0.01"))

    await db.commit()
    await db.refresh(part)

    return part

async def delete_part(db: AsyncSession, part_id: uuid.UUID) -> None:
    part = await db.get(Part, part_id)
    if part is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Part not found.")

    try:
        await db.delete(part)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot delete part that has usage history in service orders.") from exc

async def issue_part_to_order(db: AsyncSession, order_id: uuid.UUID, actor: AuthenticatedActor, payload: OrderPartCreateRequest) -> OrderPartResponse:
    order = await db.get(ServiceOrder, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service order not found.")

    if actor.role == ActorRole.MECHANIC and order.mechanic_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only register parts for orders assigned to you.")
    if order.status == OrderStatus.CANCELLED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot issue parts to a cancelled service order.")

    estimate = await db.scalar(select(Estimate).where(Estimate.order_id == order_id))
    if estimate is not None and estimate.status == EstimateStatus.ACCEPTED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot add parts after the order estimate has been accepted.")

    part = await db.scalar(select(Part).where(Part.id == payload.part_id).with_for_update())
    if part is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Part not found.")

    if part.stock_quantity < payload.quantity:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Insufficient stock. Available: {part.stock_quantity}.")

    part.stock_quantity -= payload.quantity
    order_part = OrderPart(
        order_id=order.id,
        part_id=part.id,
        quantity=payload.quantity,
        unit_price=part.unit_price,
    )
    db.add(order_part)
    
    await db.flush()

    await _sync_draft_estimate_parts_cost(db, order.id)
    
    await db.commit()

    created = await db.scalar(select(OrderPart).options(selectinload(OrderPart.part)).where(OrderPart.id == order_part.id))
    assert created is not None

    return _to_order_part_response(created)

async def list_order_parts(db: AsyncSession, order_id: uuid.UUID, actor: AuthenticatedActor) -> list[OrderPartResponse]:
    order = await db.get(ServiceOrder, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service order not found.")

    if actor.role == ActorRole.CUSTOMER and order.customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this service order.")
    if actor.role == ActorRole.MECHANIC and order.mechanic_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This service order is not assigned to you.")

    rows = list((await db.scalars(select(OrderPart).options(selectinload(OrderPart.part)).where(OrderPart.order_id == order_id).order_by(OrderPart.created_at.asc()))).all())

    return [_to_order_part_response(row) for row in rows]

async def list_usage_history(db: AsyncSession, part_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None) -> list[OrderPartResponse]:
    stmt = select(OrderPart).options(selectinload(OrderPart.part))

    if part_id is not None:
        stmt = stmt.where(OrderPart.part_id == part_id)
    if order_id is not None:
        stmt = stmt.where(OrderPart.order_id == order_id)

    rows = list((await db.scalars(stmt.order_by(OrderPart.created_at.desc()))).all())

    return [_to_order_part_response(row) for row in rows]

async def delete_order_part(db: AsyncSession, order_id: uuid.UUID, order_part_id: uuid.UUID) -> None:
    order_part = await db.scalar(select(OrderPart).where(OrderPart.id == order_part_id, OrderPart.order_id == order_id))
    if order_part is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order part record not found.")

    estimate = await db.scalar(select(Estimate).where(Estimate.order_id == order_id))
    if estimate is not None and estimate.status == EstimateStatus.ACCEPTED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot remove parts after the order estimate has been accepted.")

    part = await db.scalar(select(Part).where(Part.id == order_part.part_id).with_for_update())
    if part is not None:
        part.stock_quantity += order_part.quantity

    await db.delete(order_part)
    await db.flush()

    await _sync_draft_estimate_parts_cost(db, order_id)
    await db.commit()