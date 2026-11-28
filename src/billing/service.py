#Responsible for Estimate and Payment operations, including estimate generation, customer decisions, payment registration, balance calculation, and deletion

import datetime
import uuid
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AuthenticatedActor
from src.billing.models import Estimate, EstimateStatus, Payment
from src.billing.schemas import (
    EstimateCreateRequest,
    EstimateDecisionRequest,
    EstimateUpdateRequest,
    OrderPaymentSummaryResponse,
    PaymentCreateRequest,
    PaymentResponse,
    PaymentUpdateRequest,
)
from src.core.config import settings
from src.core.security import ActorRole
from src.inventory.models import OrderPart
from src.orders.models import ServiceOrder

def _ensure_aware(dt: datetime.datetime) -> datetime.datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ZoneInfo(settings.workshop_timezone)).astimezone(datetime.timezone.utc)

    return dt.astimezone(datetime.timezone.utc)

async def _calculate_parts_cost(db: AsyncSession, order_id: uuid.UUID) -> Decimal:
    parts_sum = await db.scalar(select(func.coalesce(func.sum(OrderPart.quantity * OrderPart.unit_price), 0)).where(OrderPart.order_id == order_id))

    return Decimal(parts_sum).quantize(Decimal("0.01")) # pyright: ignore[reportArgumentType]

async def create_estimate(db: AsyncSession, order_id: uuid.UUID, payload: EstimateCreateRequest) -> Estimate:
    order = await db.get(ServiceOrder, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service order not found.")

    existing = await db.scalar(select(Estimate).where(Estimate.order_id == order_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An estimate already exists for this service order.")

    labor_cost = payload.labor_cost.quantize(Decimal("0.01"))
    parts_cost = await _calculate_parts_cost(db, order_id)
    total = (labor_cost + parts_cost).quantize(Decimal("0.01"))

    estimate = Estimate(
        order_id=order_id,
        labor_cost=labor_cost,
        parts_cost=parts_cost,
        total=total,
        status=EstimateStatus.DRAFT,
    )
    db.add(estimate)
    
    await db.commit()
    await db.refresh(estimate)

    return estimate

async def get_estimate(db: AsyncSession, order_id: uuid.UUID, actor: AuthenticatedActor) -> Estimate:
    order = await db.get(ServiceOrder, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service order not found.")

    if actor.role == ActorRole.CUSTOMER and order.customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this estimate.")
    if actor.role == ActorRole.MECHANIC and order.mechanic_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This service order is not assigned to you.")

    estimate = await db.scalar(select(Estimate).where(Estimate.order_id == order_id))
    if estimate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estimate not found for this service order.")

    return estimate

async def update_estimate(db: AsyncSession, order_id: uuid.UUID, payload: EstimateUpdateRequest) -> Estimate:
    estimate = await db.scalar(select(Estimate).where(Estimate.order_id == order_id))
    if estimate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estimate not found for this service order.")

    if estimate.status == EstimateStatus.ACCEPTED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Accepted estimates cannot be modified.")
    if estimate.status != EstimateStatus.DRAFT:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only draft estimates can be modified.")

    estimate.labor_cost = payload.labor_cost.quantize(Decimal("0.01"))
    estimate.parts_cost = await _calculate_parts_cost(db, order_id)
    estimate.total = (estimate.labor_cost + estimate.parts_cost).quantize(Decimal("0.01"))

    await db.commit()
    await db.refresh(estimate)

    return estimate

async def set_estimate_decision(db: AsyncSession, order_id: uuid.UUID, actor: AuthenticatedActor, payload: EstimateDecisionRequest) -> Estimate:
    order = await db.get(ServiceOrder, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service order not found.")

    if actor.role == ActorRole.CUSTOMER and order.customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only respond to estimates for your own orders.")

    estimate = await db.scalar(select(Estimate).where(Estimate.order_id == order_id))
    if estimate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estimate not found for this service order.")

    if estimate.status != EstimateStatus.DRAFT:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A decision has already been recorded for this estimate.")

    estimate.parts_cost = await _calculate_parts_cost(db, order_id)
    estimate.total = (estimate.labor_cost + estimate.parts_cost).quantize(Decimal("0.01"))
    estimate.status = payload.decision

    await db.commit()
    await db.refresh(estimate)

    return estimate

async def delete_estimate(db: AsyncSession, order_id: uuid.UUID) -> None:
    estimate = await db.scalar(select(Estimate).where(Estimate.order_id == order_id))
    if estimate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estimate not found for this service order.")

    await db.delete(estimate)
    await db.commit()

async def create_payment(db: AsyncSession, order_id: uuid.UUID, payload: PaymentCreateRequest) -> Payment:
    order = await db.get(ServiceOrder, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service order not found.")

    paid_at = _ensure_aware(payload.paid_at) if payload.paid_at is not None else datetime.datetime.now(datetime.timezone.utc)

    payment = Payment(
        order_id=order_id,
        amount=payload.amount.quantize(Decimal("0.01")),
        method=payload.method,
        paid_at=paid_at,
    )
    db.add(payment)
    
    await db.commit()
    await db.refresh(payment)

    return payment

async def get_order_payment_summary(db: AsyncSession, order_id: uuid.UUID, actor: AuthenticatedActor) -> OrderPaymentSummaryResponse:
    order = await db.get(ServiceOrder, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service order not found.")

    if actor.role == ActorRole.CUSTOMER and order.customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this service order's payments.")

    estimate = await db.scalar(select(Estimate).where(Estimate.order_id == order_id))
    payments = list((await db.scalars(select(Payment).where(Payment.order_id == order_id).order_by(Payment.paid_at.asc()))).all())

    total_paid = sum((p.amount for p in payments), Decimal("0.00")).quantize(Decimal("0.01"))
    estimate_total = estimate.total if estimate is not None else None
    remaining_balance = max(estimate_total - total_paid, Decimal("0.00")).quantize(Decimal("0.01")) if estimate_total is not None else None
    is_paid = estimate_total is not None and total_paid >= estimate_total

    return OrderPaymentSummaryResponse(
        order_id=order_id,
        estimate_total=estimate_total,
        total_paid=total_paid,
        remaining_balance=remaining_balance,
        is_paid=is_paid,
        payments=[PaymentResponse.model_validate(p) for p in payments],
    )

async def update_payment(db: AsyncSession, payment_id: uuid.UUID, payload: PaymentUpdateRequest) -> Payment:
    payment = await db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found.")

    if payload.amount is not None:
        payment.amount = payload.amount.quantize(Decimal("0.01"))
    if payload.method is not None:
        payment.method = payload.method
    if payload.paid_at is not None:
        payment.paid_at = _ensure_aware(payload.paid_at)

    await db.commit()
    await db.refresh(payment)

    return payment

async def delete_payment(db: AsyncSession, payment_id: uuid.UUID) -> None:
    payment = await db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found.")

    await db.delete(payment)
    await db.commit()