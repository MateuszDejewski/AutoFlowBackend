#Responsible for initializing the FastAPI application, configuring middleware, and defining access routes into the backend

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.appointments.router import router as appointments_router
from src.auth.router import router as auth_router
from src.billing.router import router as billing_router
from src.core.config import settings
from src.customers.router import router as customers_router
from src.inventory.router import router as inventory_router
from src.notifications.scheduler import shutdown_scheduler, start_scheduler
from src.orders.router import router as orders_router
from src.time_tracking.router import router as time_tracking_router
from src.users.router import router as users_router
from src.vehicles.router import router as vehicles_router
from src.workstations.router import router as workstations_router

@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if settings.enable_scheduler:
        start_scheduler()
    yield
    if settings.enable_scheduler:
        shutdown_scheduler()

app = FastAPI(title="AutoFlow Workshop API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(customers_router)
app.include_router(vehicles_router)
app.include_router(workstations_router)
app.include_router(appointments_router)
app.include_router(orders_router)
app.include_router(inventory_router)
app.include_router(time_tracking_router)
app.include_router(billing_router)

@app.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}