#Responsible for Appointment operations, including slot availability, booking, cancellation, manager scheduling, order intake, and deletion

import datetime
import uuid
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.appointments.models import Appointment, AppointmentStatus
from src.appointments.schemas import (
    AppointmentCreateRequest,
    AppointmentUpdateRequest,
    AvailableSlotResponse,
    CreateOrderFromAppointmentRequest,
    ManagerCalendarDashboardResponse,
    WorkstationSlotSummary,
    WorkstationUtilizationResponse,
)
from src.auth.dependencies import AuthenticatedActor
from src.core.config import settings
from src.core.security import ActorRole
from src.orders.models import OrderStatus, ServiceOrder
from src.orders.service import order_details_query
from src.users.models import User, UserRole
from src.vehicles.models import Vehicle
from src.workstations.models import Workstation

def appointment_details_query():
    #Eager-loads relationships needed by AppointmentResponse display fields
    return select(Appointment).options(
        selectinload(Appointment.customer),
        selectinload(Appointment.vehicle),
        selectinload(Appointment.station),
    )

async def _load_appointment(db: AsyncSession, appointment_id: uuid.UUID) -> Appointment | None:
    #populate_existing refreshes relationships of objects already in the session (e.g. after station_id changed)
    return await db.scalar(appointment_details_query().where(Appointment.id == appointment_id).execution_options(populate_existing=True))

def _ensure_aware(dt: datetime.datetime) -> datetime.datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ZoneInfo(settings.workshop_timezone)).astimezone(datetime.timezone.utc)

    return dt.astimezone(datetime.timezone.utc)

async def _ensure_vehicle_is_free(db: AsyncSession, vehicle_id: uuid.UUID, start_utc: datetime.datetime, end_utc: datetime.datetime, exclude_appointment_id: uuid.UUID | None = None) -> None:
    #A vehicle can only be at one workstation at a time, so it cannot have two overlapping active appointments
    query = select(Appointment.id).where(
        Appointment.vehicle_id == vehicle_id,
        Appointment.status != AppointmentStatus.CANCELLED,
        Appointment.start_time < end_utc,
        Appointment.end_time > start_utc,
    )
    if exclude_appointment_id is not None:
        query = query.where(Appointment.id != exclude_appointment_id)
    if await db.scalar(query.limit(1)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This vehicle already has an appointment during this time range.")

def _day_bounds(target_date: datetime.date) -> tuple[datetime.datetime, datetime.datetime]:
    tz = ZoneInfo(settings.workshop_timezone)
    day_start = datetime.datetime(target_date.year, target_date.month, target_date.day, settings.workshop_open_hour, 0, tzinfo=tz)
    day_end = datetime.datetime(target_date.year, target_date.month, target_date.day, settings.workshop_close_hour, 0, tzinfo=tz)

    return day_start, day_end

async def get_available_slots(db: AsyncSession, target_date: datetime.date, duration_minutes: int | None = None) -> list[AvailableSlotResponse]:
    slot_minutes = duration_minutes or settings.default_appointment_minutes
    stations = list((await db.scalars(select(Workstation).order_by(Workstation.name))).all())
    if not stations:
        return []

    day_start, day_end = _day_bounds(target_date)
    day_start_utc = day_start.astimezone(datetime.timezone.utc)
    day_end_utc = day_end.astimezone(datetime.timezone.utc)

    existing = list(
        (
            await db.scalars(
                select(Appointment).where(
                    Appointment.status != AppointmentStatus.CANCELLED,
                    Appointment.start_time < day_end_utc,
                    Appointment.end_time > day_start_utc,
                )
            )
        ).all()
    )

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    slots: list[AvailableSlotResponse] = []
    current = day_start

    while current + datetime.timedelta(minutes=slot_minutes) <= day_end:
        slot_start_utc = current.astimezone(datetime.timezone.utc)
        slot_end_utc = (current + datetime.timedelta(minutes=slot_minutes)).astimezone(datetime.timezone.utc)

        if slot_start_utc > now_utc:
            busy_station_ids = {
                appt.station_id
                for appt in existing
                if appt.start_time < slot_end_utc and appt.end_time > slot_start_utc
            }
            free_count = len(stations) - len(busy_station_ids)
            if free_count > 0:
                slots.append(
                    AvailableSlotResponse(
                        start_time=slot_start_utc,
                        end_time=slot_end_utc,
                        free_workstations_count=free_count,
                    )
                )

        current += datetime.timedelta(minutes=slot_minutes)

    return slots

async def create_appointment(db: AsyncSession, customer_id: uuid.UUID, payload: AppointmentCreateRequest) -> Appointment:
    vehicle = await db.get(Vehicle, payload.vehicle_id)
    if vehicle is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found.")
    if vehicle.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only book appointments for your own vehicles.")

    start_utc = _ensure_aware(payload.start_time)
    end_utc = _ensure_aware(payload.end_time) if payload.end_time is not None else start_utc + datetime.timedelta(minutes=settings.default_appointment_minutes)

    if end_utc <= start_utc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="End time must be after start time.")
    if start_utc <= datetime.datetime.now(datetime.timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Appointment start time must be in the future.")

    #Lock workstations in a defined order to prevent concurrent double-booking
    stations = list((await db.scalars(select(Workstation).order_by(Workstation.name).with_for_update())).all())
    if not stations:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No workstations are configured in the workshop.")

    #Checked after taking the workstation locks, so concurrent bookings of the same vehicle are serialized
    await _ensure_vehicle_is_free(db, vehicle.id, start_utc, end_utc)

    busy_station_ids = set(
        (
            await db.scalars(
                select(Appointment.station_id).where(
                    Appointment.status != AppointmentStatus.CANCELLED,
                    Appointment.start_time < end_utc,
                    Appointment.end_time > start_utc,
                )
            )
        ).all()
    )

    assigned_station = next((s for s in stations if s.id not in busy_station_ids), None)
    if assigned_station is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No available workstation for the selected time slot.")

    appointment = Appointment(
        customer_id=customer_id,
        vehicle_id=vehicle.id,
        station_id=assigned_station.id,
        status=AppointmentStatus.REQUESTED,
        description=payload.description.strip() if payload.description else None,
        start_time=start_utc,
        end_time=end_utc,
    )
    db.add(appointment)
    await db.commit()

    return await _load_appointment(db, appointment.id)

async def list_appointments(db: AsyncSession, actor: AuthenticatedActor, target_date: datetime.date | None = None, status_filter: AppointmentStatus | None = None, station_id: uuid.UUID | None = None) -> list[Appointment]:
    stmt = appointment_details_query()

    if actor.role == ActorRole.CUSTOMER:
        stmt = stmt.where(Appointment.customer_id == actor.id)
    elif station_id is not None:
        stmt = stmt.where(Appointment.station_id == station_id)

    if status_filter is not None:
        stmt = stmt.where(Appointment.status == status_filter)

    if target_date is not None:
        tz = ZoneInfo(settings.workshop_timezone)
        start_of_day = datetime.datetime(target_date.year, target_date.month, target_date.day, 0, 0, tzinfo=tz).astimezone(datetime.timezone.utc)
        end_of_day = start_of_day + datetime.timedelta(days=1)
        stmt = stmt.where(Appointment.start_time >= start_of_day, Appointment.start_time < end_of_day)

    result = await db.scalars(stmt.order_by(Appointment.start_time.asc()))

    return list(result.all())

async def get_appointment(db: AsyncSession, appointment_id: uuid.UUID, actor: AuthenticatedActor) -> Appointment:
    appointment = await _load_appointment(db, appointment_id)
    if appointment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    if actor.role == ActorRole.CUSTOMER and appointment.customer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this appointment.")

    return appointment

async def cancel_customer_appointment(db: AsyncSession, appointment_id: uuid.UUID, customer_id: uuid.UUID) -> Appointment:
    appointment = await db.get(Appointment, appointment_id)
    if appointment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")
    if appointment.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only cancel your own appointments.")
    if appointment.status in (AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This appointment cannot be cancelled.")

    cutoff = datetime.timedelta(hours=settings.cancel_cutoff_hours)
    if appointment.start_time - datetime.datetime.now(datetime.timezone.utc) < cutoff:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Appointments must be cancelled at least {settings.cancel_cutoff_hours} hours before start time.")

    appointment.status = AppointmentStatus.CANCELLED
    await db.commit()

    return await _load_appointment(db, appointment.id)

async def update_appointment(db: AsyncSession, appointment_id: uuid.UUID, payload: AppointmentUpdateRequest) -> Appointment:
    appointment = await db.get(Appointment, appointment_id)
    if appointment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    new_station_id = payload.station_id or appointment.station_id
    new_start = _ensure_aware(payload.start_time) if payload.start_time is not None else appointment.start_time
    new_end = _ensure_aware(payload.end_time) if payload.end_time is not None else appointment.end_time
    new_status = payload.status or appointment.status

    if new_end <= new_start:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="End time must be after start time.")

    station = await db.scalar(select(Workstation).where(Workstation.id == new_station_id).with_for_update())
    if station is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workstation not found.")

    if new_status != AppointmentStatus.CANCELLED:
        conflict = await db.scalar(
            select(Appointment).where(
                Appointment.id != appointment.id,
                Appointment.station_id == new_station_id,
                Appointment.status != AppointmentStatus.CANCELLED,
                Appointment.start_time < new_end,
                Appointment.end_time > new_start,
            )
        )
        if conflict is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Selected workstation is already booked during this time range.")
        await _ensure_vehicle_is_free(db, appointment.vehicle_id, new_start, new_end, exclude_appointment_id=appointment.id)

    appointment.station_id = new_station_id
    appointment.start_time = new_start
    appointment.end_time = new_end
    appointment.status = new_status
    if "description" in payload.model_fields_set:
        appointment.description = payload.description.strip() if payload.description else None

    await db.commit()

    return await _load_appointment(db, appointment.id)

async def delete_appointment(db: AsyncSession, appointment_id: uuid.UUID) -> None:
    appointment = await db.get(Appointment, appointment_id)
    if appointment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    try:
        await db.delete(appointment)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot delete appointment because it is referenced by other records.") from exc

async def get_manager_dashboard(db: AsyncSession, target_date: datetime.date) -> ManagerCalendarDashboardResponse:
    stations = list((await db.scalars(select(Workstation).order_by(Workstation.name))).all())
    day_start, day_end = _day_bounds(target_date)
    capacity_minutes = int((day_end - day_start).total_seconds() // 60)

    tz = ZoneInfo(settings.workshop_timezone)
    range_start = datetime.datetime(target_date.year, target_date.month, target_date.day, 0, 0, tzinfo=tz).astimezone(datetime.timezone.utc)
    range_end = range_start + datetime.timedelta(days=1)

    appointments = list(
        (
            await db.scalars(
                select(Appointment)
                .options(selectinload(Appointment.vehicle))
                .where(
                    Appointment.start_time >= range_start,
                    Appointment.start_time < range_end,
                )
                .order_by(Appointment.start_time.asc())
            )
        ).unique().all()
    )

    active_appointments = [a for a in appointments if a.status != AppointmentStatus.CANCELLED]
    pending_count = sum(1 for a in active_appointments if a.status == AppointmentStatus.REQUESTED)

    workstation_rows: list[WorkstationUtilizationResponse] = []
    active_station_count = 0

    for station in stations:
        station_appts = [a for a in active_appointments if a.station_id == station.id]
        if station_appts:
            active_station_count += 1
        booked_minutes = sum(int((a.end_time - a.start_time).total_seconds() // 60) for a in station_appts)
        workstation_rows.append(
            WorkstationUtilizationResponse(
                station_id=station.id,
                station_name=station.name,
                appointments_count=len(station_appts),
                booked_minutes=booked_minutes,
                capacity_minutes=capacity_minutes,
                slots=[
                    WorkstationSlotSummary(
                        appointment_id=a.id,
                        start_time=a.start_time,
                        end_time=a.end_time,
                        vehicle_registration=a.vehicle.registration_number,
                        status=a.status,
                    )
                    for a in station_appts
                ],
            )
        )

    return ManagerCalendarDashboardResponse(
        date=target_date,
        appointments_today=len(active_appointments),
        pending_acceptance=pending_count,
        active_workstations=active_station_count,
        total_workstations=len(stations),
        workstations=workstation_rows,
    )

async def create_order_from_appointment(db: AsyncSession, appointment_id: uuid.UUID, payload: CreateOrderFromAppointmentRequest) -> ServiceOrder:
    appointment = await db.get(Appointment, appointment_id)
    if appointment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")
    if appointment.order_id is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This appointment already has a linked service order.")
    if appointment.status == AppointmentStatus.CANCELLED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot create a service order from a cancelled appointment.")

    if payload.mechanic_id is not None:
        mechanic = await db.get(User, payload.mechanic_id)
        if mechanic is None or not mechanic.is_active or mechanic.role != UserRole.MECHANIC:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selected user is not an active mechanic.")

    description = payload.description.strip() if payload.description else (appointment.description or "Service intake")

    order = ServiceOrder(
        customer_id=appointment.customer_id,
        vehicle_id=appointment.vehicle_id,
        mechanic_id=payload.mechanic_id,
        status=OrderStatus.RECEIVED,
        priority=payload.priority,
        description=description,
        mileage_at_intake=payload.mileage_at_intake,
        deadline=payload.deadline,
    )
    db.add(order)
    await db.flush()

    appointment.order_id = order.id
    if appointment.status == AppointmentStatus.REQUESTED:
        appointment.status = AppointmentStatus.SCHEDULED

    vehicle = await db.get(Vehicle, appointment.vehicle_id)
    if vehicle is not None:
        vehicle.mileage = payload.mileage_at_intake

    await db.commit()

    created_order = await db.scalar(order_details_query().where(ServiceOrder.id == order.id).execution_options(populate_existing=True))
    assert created_order is not None

    return created_order