#Responsible for configuring Alembic migrations and managing database schema changes

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from src.core.config import settings
from src.db.base import Base

#Import all models so Alembic autogenerate detects them
from src.appointments.models import Appointment  # noqa: F401
from src.billing.models import Estimate, Payment  # noqa: F401
from src.customers.models import Customer  # noqa: F401
from src.inventory.models import OrderPart, Part  # noqa: F401
from src.orders.models import OrderPhoto, ServiceOrder  # noqa: F401
from src.time_tracking.models import TimeEntry  # noqa: F401
from src.users.models import User  # noqa: F401
from src.vehicles.models import Vehicle  # noqa: F401
from src.workstations.models import WorkStation  # noqa: F401

config = context.config

#Escape '%' so ConfigParser does not treat URL-encoded characters as interpolation
config.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()

def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()

async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()

def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()