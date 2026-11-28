#Responsible for routing Estimate and Payment endpoints, including estimate management, customer decisions, payment registration, and payment summaries

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AuthenticatedActor, get_current_actor, require_roles
from src.billing import service
from src.billing.schemas import (
    EstimateCreateRequest,
    EstimateDecisionRequest,
    EstimateResponse,
    EstimateUpdateRequest,
    OrderPaymentSummaryResponse,
    PaymentCreateRequest,
    PaymentResponse,
    PaymentUpdateRequest,
)
from src.core.security import ActorRole
from src.db.session import get_db

router = APIRouter(prefix="/api/v1", tags=["Billing"])
admin_only = Depends(require_roles(ActorRole.ADMIN))
manager_or_admin = Depends(require_roles(ActorRole.MANAGER, ActorRole.ADMIN))
customer_manager_admin = require_roles(ActorRole.CUSTOMER, ActorRole.MANAGER, ActorRole.ADMIN)

@router.post("/orders/{order_id}/estimate", response_model=EstimateResponse, status_code=status.HTTP_201_CREATED, dependencies=[manager_or_admin])
async def create_estimate(order_id: uuid.UUID, payload: EstimateCreateRequest, db: AsyncSession = Depends(get_db)) -> EstimateResponse:
    estimate = await service.create_estimate(
        db=db,
        order_id=order_id,
        payload=payload,
    )

    return EstimateResponse.model_validate(estimate)

@router.get("/orders/{order_id}/estimate", response_model=EstimateResponse)
async def get_estimate(order_id: uuid.UUID, actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> EstimateResponse:
    estimate = await service.get_estimate(
        db=db,
        order_id=order_id,
        actor=actor,
    )

    return EstimateResponse.model_validate(estimate)

@router.patch("/orders/{order_id}/estimate", response_model=EstimateResponse, dependencies=[manager_or_admin])
async def update_estimate(order_id: uuid.UUID, payload: EstimateUpdateRequest, db: AsyncSession = Depends(get_db)) -> EstimateResponse:
    estimate = await service.update_estimate(
        db=db,
        order_id=order_id,
        payload=payload,
    )

    return EstimateResponse.model_validate(estimate)

@router.patch("/orders/{order_id}/estimate/decision", response_model=EstimateResponse)
async def decide_estimate(order_id: uuid.UUID, payload: EstimateDecisionRequest, actor: AuthenticatedActor = Depends(customer_manager_admin), db: AsyncSession = Depends(get_db)) -> EstimateResponse:
    estimate = await service.set_estimate_decision(
        db=db,
        order_id=order_id,
        actor=actor,
        payload=payload,
    )

    return EstimateResponse.model_validate(estimate)

@router.delete("/orders/{order_id}/estimate", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_estimate(order_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_estimate(db, order_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.post("/orders/{order_id}/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED, dependencies=[manager_or_admin])
async def create_payment(order_id: uuid.UUID, payload: PaymentCreateRequest, db: AsyncSession = Depends(get_db)) -> PaymentResponse:
    payment = await service.create_payment(
        db=db,
        order_id=order_id,
        payload=payload,
    )

    return PaymentResponse.model_validate(payment)

@router.get("/orders/{order_id}/payments", response_model=OrderPaymentSummaryResponse)
async def get_order_payment_summary(order_id: uuid.UUID, actor: AuthenticatedActor = Depends(customer_manager_admin), db: AsyncSession = Depends(get_db)) -> OrderPaymentSummaryResponse:
    return await service.get_order_payment_summary(
        db=db,
        order_id=order_id,
        actor=actor,
    )

@router.patch("/payments/{payment_id}", response_model=PaymentResponse, dependencies=[admin_only])
async def update_payment(payment_id: uuid.UUID, payload: PaymentUpdateRequest, db: AsyncSession = Depends(get_db)) -> PaymentResponse:
    payment = await service.update_payment(
        db=db,
        payment_id=payment_id,
        payload=payload,
    )

    return PaymentResponse.model_validate(payment)

@router.delete("/payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_payment(payment_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_payment(db, payment_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)