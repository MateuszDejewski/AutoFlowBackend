#Responsible for defining the ServiceOrder and OrderPhoto models

import datetime
import enum
import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, Enum as SQLEnum, ForeignKey, Identity, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.appointments.models import Appointment
    from src.customers.models import Customer
    from src.users.models import User
    from src.vehicles.models import Vehicle

class OrderStatus(str, enum.Enum):
    RECEIVED = "RECEIVED"
    IN_PROGRESS = "IN_PROGRESS"
    WAITING_FOR_PARTS = "WAITING_FOR_PARTS"
    READY = "READY"
    PICKED_UP = "PICKED_UP"
    CANCELLED = "CANCELLED"

class OrderPriority(str, enum.Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"

class ServiceOrder(Base):
    __tablename__ = "service_orders"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_seq: Mapped[int] = mapped_column(Integer, Identity(start=1000), unique=True, nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), index=True, nullable=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("vehicles.id", ondelete="RESTRICT"), index=True, nullable=False)
    mechanic_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=True)
    status: Mapped[OrderStatus] = mapped_column(SQLEnum(OrderStatus, name="order_status"), default=OrderStatus.RECEIVED, index=True, nullable=False)
    priority: Mapped[OrderPriority] = mapped_column(SQLEnum(OrderPriority, name="order_priority"), default=OrderPriority.NORMAL, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    mileage_at_intake: Mapped[int] = mapped_column(Integer, nullable=False)
    deadline: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc), server_default=func.now(), nullable=False)
    completed_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completion_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    customer: Mapped["Customer"] = relationship()
    vehicle: Mapped["Vehicle"] = relationship()
    mechanic: Mapped["User | None"] = relationship()
    photos: Mapped[list["OrderPhoto"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    appointment: Mapped["Appointment | None"] = relationship(back_populates="order", uselist=False)

    @property
    def order_number(self) -> str:
        return f"SO-{self.created_at.year}-{self.order_seq}"

    #Denormalized read-only fields for API clients (relationships must be eager-loaded, see orders.service.order_details_query)
    @property
    def customer_name(self) -> str:
        return f"{self.customer.first_name} {self.customer.last_name}"

    @property
    def customer_phone(self) -> str:
        return self.customer.phone

    @property
    def vehicle_name(self) -> str:
        return f"{self.vehicle.brand} {self.vehicle.model}"

    @property
    def registration_number(self) -> str:
        return self.vehicle.registration_number

    @property
    def mechanic_name(self) -> str | None:
        return f"{self.mechanic.first_name} {self.mechanic.last_name}" if self.mechanic is not None else None

    @property
    def appointment_id(self) -> uuid.UUID | None:
        return self.appointment.id if self.appointment is not None else None

    @property
    def appointment_start(self) -> datetime.datetime | None:
        return self.appointment.start_time if self.appointment is not None else None

    @property
    def appointment_end(self) -> datetime.datetime | None:
        return self.appointment.end_time if self.appointment is not None else None

    @property
    def station_name(self) -> str | None:
        return self.appointment.station.name if self.appointment is not None else None

class OrderPhoto(Base):
    __tablename__ = "order_photos"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("service_orders.id", ondelete="CASCADE"), index=True, nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc), server_default=func.now(), nullable=False)

    order: Mapped["ServiceOrder"] = relationship(back_populates="photos")