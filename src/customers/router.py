#Responsible for routing Customer endpoints, including profile management, staff search, repair history, admin updates, and deletion

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AuthenticatedActor, get_current_actor, require_roles
from src.core.security import ActorRole
from src.customers import service
from src.customers.schemas import (
    CustomerAdminUpdateRequest,
    CustomerProfileUpdateRequest,
    CustomerResponse,
    CustomerWithVehiclesResponse,
)
from src.db.session import get_db
from src.orders import service as orders_service
from src.orders.schemas import ServiceOrderResponse

router = APIRouter(prefix="/api/v1/customers", tags=["Customers"])
admin_only = Depends(require_roles(ActorRole.ADMIN))
staff_only = Depends(require_roles(ActorRole.ADMIN, ActorRole.MANAGER, ActorRole.MECHANIC))

@router.get("/me", response_model=CustomerWithVehiclesResponse)
async def get_my_profile(actor: AuthenticatedActor = Depends(require_roles(ActorRole.CUSTOMER)), db: AsyncSession = Depends(get_db)) -> CustomerWithVehiclesResponse:
    customer = await service.get_customer_profile(db, actor.id)

    return CustomerWithVehiclesResponse.model_validate(customer)

@router.patch("/me", response_model=CustomerResponse)
async def update_my_profile(payload: CustomerProfileUpdateRequest, actor: AuthenticatedActor = Depends(require_roles(ActorRole.CUSTOMER)), db: AsyncSession = Depends(get_db)) -> CustomerResponse:
    customer = await service.update_customer_profile(
        db=db,
        customer_id=actor.id,
        payload=payload,
    )

    return CustomerResponse.model_validate(customer)

@router.get("", response_model=list[CustomerWithVehiclesResponse], dependencies=[staff_only])
async def search_customers(query: str | None = Query(default=None, description="Search by last name, phone, or registration number"), db: AsyncSession = Depends(get_db)) -> list[CustomerWithVehiclesResponse]:
    customers = await service.search_customers(db, query)

    return [CustomerWithVehiclesResponse.model_validate(c) for c in customers]

@router.get("/{customer_id}", response_model=CustomerWithVehiclesResponse, dependencies=[staff_only])
async def get_customer_by_id(customer_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> CustomerWithVehiclesResponse:
    customer = await service.get_customer_profile(db, customer_id)

    return CustomerWithVehiclesResponse.model_validate(customer)

@router.get("/{customer_id}/orders", response_model=list[ServiceOrderResponse])
async def list_customer_repair_history(customer_id: uuid.UUID, actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> list[ServiceOrderResponse]:
    orders = await orders_service.list_customer_orders(
        db=db,
        customer_id=customer_id,
        actor=actor,
    )

    return [ServiceOrderResponse.model_validate(o) for o in orders]

@router.patch("/{customer_id}", response_model=CustomerResponse, dependencies=[admin_only])
async def update_customer(customer_id: uuid.UUID, payload: CustomerAdminUpdateRequest, db: AsyncSession = Depends(get_db)) -> CustomerResponse:
    customer = await service.update_customer_by_admin(
        db=db,
        customer_id=customer_id,
        payload=payload,
    )

    return CustomerResponse.model_validate(customer)

@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_customer(customer_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_customer(db, customer_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)