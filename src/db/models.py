#Responsible for importing all ORM models so SQLAlchemy registers every mapper and relationship

from src.appointments.models import Appointment  # noqa: F401
from src.billing.models import Estimate, Payment  # noqa: F401
from src.customers.models import Customer  # noqa: F401
from src.inventory.models import OrderPart, Part  # noqa: F401
from src.orders.models import OrderPhoto, ServiceOrder  # noqa: F401
from src.time_tracking.models import TimeEntry  # noqa: F401
from src.users.models import User  # noqa: F401
from src.vehicles.models import Vehicle  # noqa: F401
from src.workstations.models import Workstation  # noqa: F401