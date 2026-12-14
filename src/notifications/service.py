#Responsible for Notification operations, including booking confirmations, order status alerts, appointment reminders, and inspection reminders

import datetime
import logging
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from src.appointments.models import Appointment, AppointmentStatus
from src.core.config import settings
from src.customers.models import Customer
from src.db.session import AsyncSessionLocal
from src.notifications import email_client, push_client
from src.orders.models import OrderStatus, ServiceOrder
from src.users.models import User, UserRole
from src.vehicles.models import Vehicle

logger = logging.getLogger(__name__)

def _format_local_datetime(dt: datetime.datetime) -> str:
    local_dt = dt.astimezone(ZoneInfo(settings.workshop_timezone))

    return local_dt.strftime("%d.%m.%Y %H:%M")

async def notify_appointment_created(appointment_id: uuid.UUID) -> None:
    try:
        async with AsyncSessionLocal() as db:
            appointment = await db.scalar(
                select(Appointment)
                .options(selectinload(Appointment.customer), selectinload(Appointment.vehicle))
                .where(Appointment.id == appointment_id)
            )
            if appointment is None:
                return

            managers = list((await db.scalars(select(User).where(User.role == UserRole.MANAGER, User.is_active.is_(True)))).all())
            formatted_start = _format_local_datetime(appointment.start_time)
            vehicle_label = f"{appointment.vehicle.brand} {appointment.vehicle.model} ({appointment.vehicle.registration_number})"

            customer_subject = "AutoFlow: Appointment booking received"
            customer_body = f"Your appointment for {vehicle_label} on {formatted_start} has been received and is awaiting confirmation."

            await email_client.send_email(
                to_email=appointment.customer.email,
                subject=customer_subject,
                body=customer_body,
            )
            await push_client.send_push(
                push_token=appointment.customer.push_token,
                title=customer_subject,
                body=customer_body,
                data={"type": "appointment_created", "appointment_id": str(appointment.id)},
            )

            manager_subject = "AutoFlow: New appointment awaiting confirmation"
            manager_body = f"Customer {appointment.customer.first_name} {appointment.customer.last_name} booked {vehicle_label} for {formatted_start}."
            for manager in managers:
                await email_client.send_email(
                    to_email=manager.email,
                    subject=manager_subject,
                    body=manager_body,
                )
    
    except Exception:
        logger.exception("Error processing booking notifications for appointment %s.", appointment_id)

async def notify_order_status_changed(order_id: uuid.UUID, new_status: OrderStatus) -> None:
    try:
        async with AsyncSessionLocal() as db:
            order = await db.scalar(
                select(ServiceOrder)
                .options(selectinload(ServiceOrder.customer), selectinload(ServiceOrder.vehicle))
                .where(ServiceOrder.id == order_id)
            )
            if order is None:
                return

            vehicle_label = f"{order.vehicle.brand} {order.vehicle.model} ({order.vehicle.registration_number})"
            if new_status == OrderStatus.READY:
                subject = f"AutoFlow: Vehicle ready for pickup ({order.order_number})"
                body = f"Your vehicle {vehicle_label} for service order {order.order_number} is ready for pickup."
            elif new_status == OrderStatus.CANCELLED:
                subject = f"AutoFlow: Service order {order.order_number} cancelled"
                body = f"Service order {order.order_number} for {vehicle_label} has been cancelled."
            else:
                subject = f"AutoFlow: Service order {order.order_number} status updated"
                body = f"The status of service order {order.order_number} for {vehicle_label} changed to {new_status.value}."

            await email_client.send_email(
                to_email=order.customer.email,
                subject=subject,
                body=body,
            )
            await push_client.send_push(
                push_token=order.customer.push_token,
                title=subject,
                body=body,
                data={"type": "order_status_changed", "order_id": str(order.id), "status": new_status.value},
            )
            
    except Exception:
        logger.exception("Error processing status change notification for order %s.", order_id)

async def send_upcoming_appointment_reminders() -> int:
    tz = ZoneInfo(settings.workshop_timezone)
    tomorrow = datetime.datetime.now(tz).date() + datetime.timedelta(days=1)
    range_start = datetime.datetime(tomorrow.year, tomorrow.month, tomorrow.day, 0, 0, tzinfo=tz).astimezone(datetime.timezone.utc)
    range_end = range_start + datetime.timedelta(days=1)

    sent_count = 0
    async with AsyncSessionLocal() as db:
        appointments = list(
            (
                await db.scalars(
                    select(Appointment)
                    .options(selectinload(Appointment.customer), selectinload(Appointment.vehicle))
                    .where(
                        Appointment.status == AppointmentStatus.SCHEDULED,
                        Appointment.start_time >= range_start,
                        Appointment.start_time < range_end,
                    )
                )
            ).all()
        )

        for appointment in appointments:
            if not appointment.customer.is_active:
                continue

            formatted_start = _format_local_datetime(appointment.start_time)
            vehicle_label = f"{appointment.vehicle.brand} {appointment.vehicle.model} ({appointment.vehicle.registration_number})"
            subject = "AutoFlow: Upcoming appointment reminder"
            body = f"Reminder: your service appointment for {vehicle_label} is scheduled for {formatted_start}."

            await email_client.send_email(
                to_email=appointment.customer.email,
                subject=subject,
                body=body,
            )
            await push_client.send_push(
                push_token=appointment.customer.push_token,
                title=subject,
                body=body,
                data={"type": "appointment_reminder", "appointment_id": str(appointment.id)},
            )
            sent_count += 1

    return sent_count

async def send_upcoming_inspection_reminders() -> int:
    tz = ZoneInfo(settings.workshop_timezone)
    today = datetime.datetime.now(tz).date()
    target_dates = [today + datetime.timedelta(days=days) for days in settings.inspection_reminder_days]
    if not target_dates:
        return 0

    sent_count = 0
    async with AsyncSessionLocal() as db:
        vehicles = list(
            (
                await db.scalars(
                    select(Vehicle)
                    .join(Customer, Vehicle.customer_id == Customer.id)
                    .options(selectinload(Vehicle.customer))
                    .where(
                        Customer.is_active.is_(True),
                        Vehicle.next_inspection_date.in_(target_dates),
                    )
                )
            ).all()
        )

        for vehicle in vehicles:
            assert vehicle.next_inspection_date is not None
            date_str = vehicle.next_inspection_date.strftime("%d.%m.%Y")
            vehicle_label = f"{vehicle.brand} {vehicle.model} ({vehicle.registration_number})"
            subject = "AutoFlow: Upcoming vehicle inspection reminder"
            body = f"Reminder: the next technical inspection for {vehicle_label} is due on {date_str}."

            await email_client.send_email(
                to_email=vehicle.customer.email,
                subject=subject,
                body=body,
            )
            await push_client.send_push(
                push_token=vehicle.customer.push_token,
                title=subject,
                body=body,
                data={"type": "inspection_reminder", "vehicle_id": str(vehicle.id)},
            )
            sent_count += 1

    return sent_count