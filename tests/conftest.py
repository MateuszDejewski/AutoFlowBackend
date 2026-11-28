#Responsible for configuring pytest fixtures, isolated test PostgreSQL sessions, and HTTP test clients

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.appointments.models import Appointment  # noqa: F401
from src.billing.models import Estimate, Payment  # noqa: F401
from src.core.config import settings
from src.core.security import ActorRole, create_access_token, hash_password
from src.customers.models import Customer
from src.db.base import Base
from src.db.session import get_db
from src.inventory.models import OrderPart, Part  # noqa: F401
from src.main import app
from src.orders.models import OrderPhoto, ServiceOrder  # noqa: F401
from src.time_tracking.models import TimeEntry  # noqa: F401
from src.users.models import User, UserRole
from src.vehicles.models import Vehicle  # noqa: F401
from src.workstations.models import Workstation  # noqa: F401

TEST_DB_URL = settings.test_database_url or settings.database_url.rsplit("/", 1)[0] + "/autoflow_test"

@pytest.fixture
async def session_factory(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    engine = create_async_engine(TEST_DB_URL, poolclass=NullPool)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr("src.notifications.service.AsyncSessionLocal", factory)
    monkeypatch.setattr("src.notifications.email_client.send_email", AsyncMock())
    monkeypatch.setattr("src.notifications.push_client.send_push", AsyncMock())

    yield factory

    await engine.dispose()

@pytest.fixture
async def db_session(session_factory: async_sessionmaker[AsyncSession]) -> AsyncGenerator[AsyncSession, None]:
    async with session_factory() as session:
        yield session

@pytest.fixture
async def client(session_factory: async_sessionmaker[AsyncSession]) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client

    app.dependency_overrides.clear()

@pytest.fixture
async def seed_actors(db_session: AsyncSession) -> dict[str, dict]:
    admin = User(
        first_name="Admin",
        last_name="Root",
        email="admin@test.com",
        password_hash=hash_password("Password123!"),
        role=UserRole.ADMIN,
        is_active=True,
    )
    manager = User(
        first_name="Anna",
        last_name="Manager",
        email="manager@test.com",
        password_hash=hash_password("Password123!"),
        role=UserRole.MANAGER,
        is_active=True,
    )
    mechanic = User(
        first_name="Mateusz",
        last_name="Mechanic",
        email="mechanic@test.com",
        password_hash=hash_password("Password123!"),
        role=UserRole.MECHANIC,
        is_active=True,
    )
    customer = Customer(
        first_name="Piotr",
        last_name="Nowak",
        phone="+48600100200",
        email="customer@test.com",
        password_hash=hash_password("Password123!"),
        is_active=True,
        push_token="sample-device-token",
    )
    other_customer = Customer(
        first_name="Jan",
        last_name="Kowalski",
        phone="+48600999888",
        email="other@test.com",
        password_hash=hash_password("Password123!"),
        is_active=True,
    )
    db_session.add_all([admin, manager, mechanic, customer, other_customer])
    await db_session.commit()

    return {
        "admin": {"id": str(admin.id), "headers": {"Authorization": f"Bearer {create_access_token(str(admin.id), ActorRole.ADMIN)}"}},
        "manager": {"id": str(manager.id), "headers": {"Authorization": f"Bearer {create_access_token(str(manager.id), ActorRole.MANAGER)}"}},
        "mechanic": {"id": str(mechanic.id), "headers": {"Authorization": f"Bearer {create_access_token(str(mechanic.id), ActorRole.MECHANIC)}"}},
        "customer": {"id": str(customer.id), "headers": {"Authorization": f"Bearer {create_access_token(str(customer.id), ActorRole.CUSTOMER)}"}},
        "other_customer": {"id": str(other_customer.id), "headers": {"Authorization": f"Bearer {create_access_token(str(other_customer.id), ActorRole.CUSTOMER)}"}},
    }