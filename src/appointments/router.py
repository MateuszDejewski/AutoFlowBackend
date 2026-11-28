#Responsible for routing Appointment endpoints, including slot availability, booking, cancellation, manager calendar, order intake, and deletion

import datetime
import uuid

from fastapi import APIRouter, Depends, Query, Response, status, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession

from src.appointments import service
from src.appointments.models import AppointmentStatus
from src.appointments.schemas import (
    AppointmentCreateRequest,
    AppointmentResponse,
    AppointmentUpdateRequest,
    AvailableSlotResponse,
    CreateOrderFromAppointmentRequest,
    ManagerCalendarDashboardResponse,
)
from src.auth.dependencies import AuthenticatedActor, get_current_actor, require_roles
from src.core.security import ActorRole
from src.db.session import get_db
from src.orders.schemas import ServiceOrderResponse
from src.notifications import service as notifications_service

router = APIRouter(prefix="/api/v1/appointments", tags=["Appointments"])
admin_only = Depends(require_roles(ActorRole.ADMIN))
manager_or_admin = Depends(require_roles(ActorRole.MANAGER, ActorRole.ADMIN))

@router.get("/available-slots", response_model=list[AvailableSlotResponse])
async def get_available_slots(date: datetime.date = Query(...), duration_minutes: int | None = Query(default=None, ge=15, le=480), actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> list[AvailableSlotResponse]:
    return await service.get_available_slots(
        db=db,
        target_date=date,
        duration_minutes=duration_minutes,
    )

@router.get("/dashboard", response_model=ManagerCalendarDashboardResponse, dependencies=[manager_or_admin])
async def get_manager_dashboard(date: datetime.date = Query(...), db: AsyncSession = Depends(get_db)) -> ManagerCalendarDashboardResponse:
    return await service.get_manager_dashboard(db, date)

@router.post("", response_model=AppointmentResponse, status_code=status.HTTP_201_CREATED)
async def create_appointment(payload: AppointmentCreateRequest, background_tasks: BackgroundTasks, actor: AuthenticatedActor = Depends(require_roles(ActorRole.CUSTOMER)), db: AsyncSession = Depends(get_db)) -> AppointmentResponse:
    appointment = await service.create_appointment(
        db=db,
        customer_id=actor.id,
        payload=payload,
    )
    
    background_tasks.add_task(notifications_service.notify_appointment_created, appointment.id)

    return AppointmentResponse.model_validate(appointment)

@router.get("", response_model=list[AppointmentResponse])
async def list_appointments(date: datetime.date | None = Query(default=None), status_filter: AppointmentStatus | None = Query(default=None, alias="status"), station_id: uuid.UUID | None = Query(default=None), actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> list[AppointmentResponse]:
    appointments = await service.list_appointments(
        db=db,
        actor=actor,
        target_date=date,
        status_filter=status_filter,
        station_id=station_id,
    )

    return [AppointmentResponse.model_validate(a) for a in appointments]

@router.get("/{appointment_id}", response_model=AppointmentResponse)
async def get_appointment(appointment_id: uuid.UUID, actor: AuthenticatedActor = Depends(get_current_actor), db: AsyncSession = Depends(get_db)) -> AppointmentResponse:
    appointment = await service.get_appointment(
        db=db,
        appointment_id=appointment_id,
        actor=actor,
    )

    return AppointmentResponse.model_validate(appointment)

@router.patch("/{appointment_id}/cancel", response_model=AppointmentResponse)
async def cancel_my_appointment(appointment_id: uuid.UUID, actor: AuthenticatedActor = Depends(require_roles(ActorRole.CUSTOMER)), db: AsyncSession = Depends(get_db)) -> AppointmentResponse:
    appointment = await service.cancel_customer_appointment(
        db=db,
        appointment_id=appointment_id,
        customer_id=actor.id,
    )

    return AppointmentResponse.model_validate(appointment)

@router.patch("/{appointment_id}", response_model=AppointmentResponse, dependencies=[manager_or_admin])
async def update_appointment(appointment_id: uuid.UUID, payload: AppointmentUpdateRequest, db: AsyncSession = Depends(get_db)) -> AppointmentResponse:
    appointment = await service.update_appointment(
        db=db,
        appointment_id=appointment_id,
        payload=payload,
    )

    return AppointmentResponse.model_validate(appointment)

@router.post("/{appointment_id}/create-order", response_model=ServiceOrderResponse, status_code=status.HTTP_201_CREATED, dependencies=[manager_or_admin])
async def create_order_from_appointment(appointment_id: uuid.UUID, payload: CreateOrderFromAppointmentRequest, db: AsyncSession = Depends(get_db)) -> ServiceOrderResponse:
    order = await service.create_order_from_appointment(
        db=db,
        appointment_id=appointment_id,
        payload=payload,
    )

    return ServiceOrderResponse.model_validate(order)

@router.delete("/{appointment_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[admin_only])
async def delete_appointment(appointment_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    await service.delete_appointment(db, appointment_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)