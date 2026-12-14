#Responsible for routing User endpoints, including employee creation, retrieval, updates, deletion, and status management

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AuthenticatedActor, require_roles
from src.core.security import ActorRole
from src.db.session import get_db
from src.users import service
from src.users.models import UserRole
from src.users.schemas import (
    AccountStatusUpdate,
    CustomerStatusResponse,
    EmployeeCreateRequest,
    EmployeeResponse,
    EmployeeUpdateRequest,
)

router = APIRouter(prefix="/api/v1/admin", tags=["Admin Account Management"])
admin_only = Depends(require_roles(ActorRole.ADMIN))

@router.post("/employees", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED, dependencies=[admin_only])
async def create_employee(payload: EmployeeCreateRequest, db: AsyncSession = Depends(get_db)) -> EmployeeResponse:
    user = await service.create_employee(db, payload)

    return EmployeeResponse.model_validate(user)

#Read access for managers too - they need the mechanic list to assign service orders
@router.get("/employees", response_model=list[EmployeeResponse], dependencies=[Depends(require_roles(ActorRole.ADMIN, ActorRole.MANAGER))])
async def list_employees(role: UserRole | None = Query(default=None), is_active: bool | None = Query(default=None), db: AsyncSession = Depends(get_db)) -> list[EmployeeResponse]:
    users = await service.list_employees(db, role=role, is_active=is_active)

    return [EmployeeResponse.model_validate(u) for u in users]

@router.patch("/employees/{user_id}", response_model=EmployeeResponse)
async def update_employee(user_id: uuid.UUID, payload: EmployeeUpdateRequest, actor: AuthenticatedActor = Depends(require_roles(ActorRole.ADMIN)), db: AsyncSession = Depends(get_db)) -> EmployeeResponse:
    user = await service.update_employee(
        db=db,
        target_user_id=user_id,
        payload=payload,
        acting_admin_id=actor.id,
    )

    return EmployeeResponse.model_validate(user)

@router.delete("/employees/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_employee(user_id: uuid.UUID, actor: AuthenticatedActor = Depends(require_roles(ActorRole.ADMIN)), db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_employee(
        db=db,
        target_user_id=user_id,
        acting_admin_id=actor.id,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.patch("/employees/{user_id}/status", response_model=EmployeeResponse)
async def update_employee_status(user_id: uuid.UUID, payload: AccountStatusUpdate, actor: AuthenticatedActor = Depends(require_roles(ActorRole.ADMIN)), db: AsyncSession = Depends(get_db)) -> EmployeeResponse:
    user = await service.set_employee_status(
        db=db,
        target_user_id=user_id,
        is_active=payload.is_active,
        acting_admin_id=actor.id,
    )

    return EmployeeResponse.model_validate(user)

@router.patch("/customers/{customer_id}/status", response_model=CustomerStatusResponse, dependencies=[admin_only])
async def update_customer_status(customer_id: uuid.UUID, payload: AccountStatusUpdate, db: AsyncSession = Depends(get_db)) -> CustomerStatusResponse:
    customer = await service.set_customer_status(
        db=db,
        customer_id=customer_id,
        is_active=payload.is_active,
    )

    return CustomerStatusResponse.model_validate(customer)