#Responsible for defining the Appointment model

import datetime
import enum
import uuid
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum as SQLEnum, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.db.base import Base

if TYPE_CHECKING:
    from src.customers.models import Customer
    from src.orders.models import ServiceOrder
    from src.vehicles.models import Vehicle
    from src.workstations.models import Workstation

class AppointmentStatus(str, enum.Enum):
    REQUESTED = "REQUESTED"
    SCHEDULED = "SCHEDULED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"

class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        Index("ix_appointments_station_time", "station_id", "start_time", "end_time"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), index=True, nullable=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("vehicles.id", ondelete="RESTRICT"), index=True, nullable=False)
    station_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("workstations.id", ondelete="RESTRICT"), index=True, nullable=False)
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("service_orders.id", ondelete="SET NULL"), unique=True, nullable=True)
    status: Mapped[AppointmentStatus] = mapped_column(SQLEnum(AppointmentStatus, name="appointment_status"), default=AppointmentStatus.REQUESTED, index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_time: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    customer: Mapped["Customer"] = relationship()
    vehicle: Mapped["Vehicle"] = relationship()
    station: Mapped["Workstation"] = relationship()
    order: Mapped["ServiceOrder | None"] = relationship(back_populates="appointment")

    #Denormalized read-only fields for API clients (relationships must be eager-loaded, see appointments.service.appointment_details_query)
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
    def station_name(self) -> str:
        return self.station.name