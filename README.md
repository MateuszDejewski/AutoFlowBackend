# AutoFlow Backend

**AutoFlow Backend** is a modular asynchronous REST API built with Python and FastAPI for managing an automotive repair workshop. It serves both mobile and web Flutter clients across four user roles: **Customers**, **Mechanics**, **Managers**, and **Administrators**.

The system handles the complete workshop lifecycle: customer self-registration and vehicle management, automated bay scheduling and appointment booking, service order intake and execution, photo attachments, spare parts inventory with atomic stock deduction, mechanic time tracking, cost estimates, payment registration, and automated email/push notifications.

---

## Table of Contents

1. [Project Structure](#1-project-structure)
2. [Libraries & Tech Stack](#2-libraries--tech-stack)
3. [Getting Started (Running Locally)](#3-getting-started-running-locally)
4. [Running Tests](#4-running-tests)
5. [Production Deployment](#5-production-deployment)
6. [Developer Notes](#6-developer-knowledge--conventions)
7. [Database Tables & Constraints](#7-database-tables--constraints)
8. [Routers & API Endpoints](#8-routers--api-endpoints)
9. [Core System Functionality](#9-core-system-functionality)

---

## 1. Project Structure

The codebase is organized by business domain. Each domain package contains its own `models.py` (SQLAlchemy ORM), `schemas.py` (Pydantic DTOs), `service.py` (business logic and transactions), and `router.py` (FastAPI endpoints).

```text
autoflow-backend/
-alembic/                  # Async Alembic database migrations
-src/
--main.py                  # FastAPI app initialization, lifespan, CORS, router mounting
--core/                    # Settings (.env), JWT & Argon2 security utilities
--db/                      # Async engine, session factory, Base metadata, model registry, admin seed
--auth/                    # Customer/staff login, registration, token refresh, RBAC dependencies
--users/                   # Admin management of employees and customer account status
--customers/               # Customer self-service profile, staff search, admin CRUD
--vehicles/                # Vehicle CRUD, mechanic mileage/inspection updates, service history
--workstations/            # Workshop bay management (Workstation)
--appointments/            # Slot availability, booking, cancellation, manager dashboard, order intake
--orders/                  # Service orders, mechanic task board, status workflow, photo uploads
--inventory/               # Spare parts catalog (Part) and order usage history (OrderPart)
--time_tracking/           # Mechanic Start/Stop timer (TimeEntry), manual edits, reports
--billing/                 # Cost estimates (Estimate) and payment logging (Payment)
--notifications/           # Stateless SMTP email client, FCM push client, APScheduler jobs
-tests/                    # Pytest integration suite using an isolated PostgreSQL test DB
-Dockerfile                # Development container image
-Dockerfile.prod           # Production container image with entrypoint migrations
-docker-compose.yml        # Development stack (PostgreSQL + API + Scheduler)
-docker-compose.prod.yml   # Production stack (PostgreSQL + multi-worker API + Scheduler)
-entrypoint.sh             # Production startup script (migrations + admin seed)
-pytest.ini                # Pytest & pytest-asyncio configuration
-requirements.txt          # Python dependencies
```

---

## 2. Libraries & Tech Stack

| Category | Library | Purpose |
| :--- | :--- | :--- |
| **API Framework** | `fastapi`, `uvicorn[standard]` | Async REST API, dependency injection, automatic OpenAPI/Swagger UI |
| **Database & ORM** | `sqlalchemy[asyncio]`, `asyncpg`, `alembic` | Async PostgreSQL queries, declarative models, schema migrations |
| **Validation & Config** | `pydantic[email]`, `pydantic-settings` | Request/response validation, email validation, `.env` loading |
| **Security & Auth** | `pyjwt`, `pwdlib[argon2]` | Stateless JWT access/refresh tokens and Argon2 password hashing |
| **File Uploads & Time** | `python-multipart`, `tzdata` | Multipart image upload parsing and IANA timezone data (`Europe/Warsaw`) |
| **Notifications** | `aiosmtplib`, `firebase-admin` | Asynchronous SMTP email delivery and Firebase Cloud Messaging (FCM) push |
| **Scheduling** | `apscheduler` | Daily cron jobs for upcoming appointment and inspection reminders |
| **Testing** | `pytest`, `pytest-asyncio`, `httpx` | Async integration testing directly against the FastAPI ASGI app |

---

## 3. Getting Started (Running Locally)

### Prerequisites
* Docker and Docker Compose

### Step 1: Create `.env`
Create a `.env` file in the repository root (do not commit it to Git). Generate `JWT_SECRET_KEY` using `openssl rand -hex 32`.

```env
# Database
DATABASE_URL=postgresql+asyncpg://autoflow:autoflow_password@db:5432/autoflow
TEST_DATABASE_URL=postgresql+asyncpg://autoflow:autoflow_password@db:5432/autoflow_test

# Authentication & Security
JWT_SECRET_KEY=replace_with_64_char_hex_secret
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7
SYSTEM_ADMIN_EMAIL=admin@autoflow.com
SYSTEM_ADMIN_PASSWORD=ChangeMe123!
CORS_ORIGINS=["http://localhost:3000","http://localhost:8080"]

# Workshop Rules & Uploads
WORKSHOP_TIMEZONE=Europe/Warsaw
WORKSHOP_OPEN_HOUR=8
WORKSHOP_CLOSE_HOUR=16
DEFAULT_APPOINTMENT_MINUTES=60
CANCEL_CUTOFF_HOURS=24
UPLOAD_DIR=uploads
MAX_PHOTO_SIZE_MB=5

# Notifications & Scheduler (leave SMTP_HOST / FIREBASE_CREDENTIALS_PATH blank to log locally)
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM_EMAIL=noreply@autoflow.com
SMTP_USE_TLS=true
FIREBASE_CREDENTIALS_PATH=
ENABLE_SCHEDULER=true
REMINDER_HOUR=8
INSPECTION_REMINDER_DAYS=[14,3]
```

### Step 2: Start Services, Migrate, and Seed Admin

```bash
# Start PostgreSQL, FastAPI (with hot reload), and the Reminder Scheduler
docker compose up -d --build

# Apply database migrations
docker compose exec api alembic upgrade head

# Seed the initial ADMIN account (idempotent)
docker compose exec api python -m src.db.seed

# (Optional, dev/test only) also load demo data: customers, mechanics, vehicles, appointments,
# orders, parts, estimates, payments... Logins/passwords are written to example_accounts_credentials.json
docker compose exec api python -m src.db.seed --demo
```

### Step 3: Access the API
* **Swagger UI:** `http://localhost:8000/docs`
* **OpenAPI Schema:** `http://localhost:8000/openapi.json`
* **Health Check:** `http://localhost:8000/health`

---

## 4. Running Tests

Integration tests run against a separate PostgreSQL database (`autoflow_test`) that is reset before each test function. External SMTP and FCM calls are automatically mocked in `tests/conftest.py`.

1. **Create the test database once:**
   ```bash
   docker compose exec db psql -U autoflow -d autoflow -c "CREATE DATABASE autoflow_test;"
   ```

2. **Run the test suite:**
   ```bash
   docker compose exec api pytest -v
   ```

3. **Manually trigger the daily reminder job:**
   ```bash
   docker compose exec api python -c "import asyncio; from src.notifications.scheduler import run_daily_reminders; asyncio.run(run_daily_reminders())"
   ```

---

## 5. Production Deployment

Production uses `Dockerfile.prod`, `entrypoint.sh`, and `docker-compose.prod.yml`:
* `entrypoint.sh` automatically runs `alembic upgrade head` and `python -m src.db.seed` before starting Uvicorn with multiple workers.
* `api` sets `ENABLE_SCHEDULER=false` and mounts a persistent Docker volume (`uploads_data`) at `/app/uploads`.
* `scheduler` runs as a single dedicated container (`python -m src.notifications.scheduler`) after `db` and `api` pass health checks, preventing duplicate reminders across API workers.

```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
```

---

## 6. Developer Notes

* **Model Registration for SQLAlchemy & Alembic:** Whenever you add a new ORM model, beside adding it to `main.py`, register it in both `alembic/env.py` (for autogenerating migrations) and `src/db/models.py` (so standalone scripts like the scheduler resolve all ORM relationships without `InvalidRequestError`).
* **Creating Migrations:** After editing any SQLAlchemy model, generate and apply a migration:
  ```bash
  docker compose exec api alembic revision --autogenerate -m "describe change"
  docker compose exec api alembic upgrade head
  ```
* **Environment Reloads:** Changing `.env` requires recreating the containers (`docker compose up -d`).
* **Valid Email Domains:** `pydantic[email]` uses `email-validator`, which rejects reserved TLDs such as `.local` or `.localhost`. Use standard domains (e.g., `admin@autoflow.com`) for `SYSTEM_ADMIN_EMAIL` and test accounts.
* **Shell Script Line Endings (Windows):** `entrypoint.sh` must use Unix **LF** line endings. `Dockerfile.prod` strips CRLF automatically via `sed -i 's/\r$//' /app/entrypoint.sh`.

---

## 7. Database Tables & Constraints

All tables use `UUID` primary keys, UTC timezone-aware timestamps (`DateTime(timezone=True)`), and `NUMERIC(10, 2)` for monetary amounts to avoid floating-point rounding errors.

| Table | Model | Purpose & Key Constraints |
| :--- | :--- | :--- |
| `users` | `User` | Staff accounts (`ADMIN`, `MANAGER`, `MECHANIC`). Unique `email`; `is_active` supports soft deactivation. |
| `customers` | `Customer` | Private individual client accounts. Unique `email`; indexed `last_name` and `phone`; nullable single-device `push_token`; `is_active` flag. |
| `vehicles` | `Vehicle` | Customer-owned vehicles (`FK -> customers`). Unique `vin`; indexed `registration_number`; tracks `mileage` and `next_inspection_date`. |
| `workstations` | `Workstation` | Physical service bays (e.g., *"Stanowisko 1"*, *"Podnośnik 2"*). Unique `name`. |
| `appointments` | `Appointment` | Customer bookings (`REQUESTED`, `SCHEDULED`, `COMPLETED`, `CANCELLED`). Links customer, vehicle, auto-assigned workstation, and optional unique `order_id`. Composite index on `(station_id, start_time, end_time)`. |
| `service_orders` | `ServiceOrder` | Workshop repair orders (`RECEIVED`, `IN_PROGRESS`, `WAITING_FOR_PARTS`, `READY`, `PICKED_UP`, `CANCELLED`) with priority (`LOW`, `NORMAL`, `HIGH`). Uses PostgreSQL `Identity(start=1000)` (`order_seq`) to format `order_number` (e.g., `SO-2026-1054`). |
| `order_photos` | `OrderPhoto` | File paths and upload timestamps for photos attached to an order (`ON DELETE CASCADE`). |
| `parts` | `Part` | Spare parts catalog with unique `part_number`, `stock_quantity`, and `unit_price`. |
| `order_parts` | `OrderPart` | Parts issued to a service order. Snapshots `unit_price` at the moment of issue and records `created_at` for usage history. |
| `time_entries` | `TimeEntry` | Mechanic work intervals (`start_time`, nullable `end_time`). Enforces one active timer per mechanic via partial unique index `uq_time_entries_active_user (user_id) WHERE end_time IS NULL`. |
| `estimates` | `Estimate` | 1:1 cost estimate per order (`unique order_id`) storing `labor_cost`, `parts_cost`, `total`, and status (`DRAFT`, `ACCEPTED`, `REJECTED`). |
| `payments` | `Payment` | Registered order payments storing `amount`, `method` (`CASH`, `CARD`, `TRANSFER`), and `paid_at`. |

---

## 8. Routers & API Endpoints

### Health (`src/main.py`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Public | Returns `{"status": "ok"}` for container health checks. |

### Authentication (`src/auth/router.py` — `/api/v1/auth`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/register` | Public | Register a new customer account. |
| `POST` | `/api/v1/auth/login/customer` | Public | Authenticate customer and overwrite `push_token` if supplied. |
| `POST` | `/api/v1/auth/login/staff` | Public | Authenticate employee (`ADMIN`, `MANAGER`, `MECHANIC`). |
| `POST` | `/api/v1/auth/refresh` | Public | Exchange a valid refresh token for new access and refresh tokens. |
| `GET` | `/api/v1/auth/me` | Any authenticated | Profile of the logged-in account (customer or employee) with its role. |

### Admin Account Management (`src/users/router.py` — `/api/v1/admin`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/admin/employees` | `ADMIN` | Create a new employee account. |
| `GET` | `/api/v1/admin/employees` | `ADMIN`, `MANAGER` | List employee accounts. Optional filters: `role` (e.g. `MECHANIC`), `is_active`. |
| `PATCH` | `/api/v1/admin/employees/{user_id}` | `ADMIN` | Update employee profile, role, or active status (self-demotion/deactivation blocked). |
| `DELETE` | `/api/v1/admin/employees/{user_id}` | `ADMIN` | Delete employee if not linked to historical records (self-deletion blocked). |
| `PATCH` | `/api/v1/admin/employees/{user_id}/status` | `ADMIN` | Activate or deactivate an employee account. |
| `PATCH` | `/api/v1/admin/customers/{customer_id}/status` | `ADMIN` | Block or unblock a customer account. |

### Customers (`src/customers/router.py` — `/api/v1/customers`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/customers/me` | `CUSTOMER` | Get own profile along with registered vehicles. |
| `PATCH` | `/api/v1/customers/me` | `CUSTOMER` | Update own `first_name`, `last_name`, or `phone`. |
| `GET` | `/api/v1/customers` | Staff | Search customers (`?query=`) by last name, phone, or vehicle plate. |
| `GET` | `/api/v1/customers/{customer_id}` | Staff | View a customer profile and vehicles. |
| `GET` | `/api/v1/customers/{customer_id}/orders` | Owner / Staff | View customer repair history. |
| `PATCH` | `/api/v1/customers/{customer_id}` | `ADMIN` | Edit customer details or active status. |
| `DELETE` | `/api/v1/customers/{customer_id}` | `ADMIN` | Delete customer (blocked with `409` if vehicles or history exist). |

### Vehicles (`src/vehicles/router.py` — `/api/v1/vehicles`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/vehicles` | `CUSTOMER` | Register a new vehicle for the logged-in customer. |
| `GET` | `/api/v1/vehicles` | Authenticated | List own vehicles (customer) or all vehicles with optional `?customer_id=` (staff). |
| `GET` | `/api/v1/vehicles/{vehicle_id}` | Owner / Staff | Get details of a specific vehicle. |
| `GET` | `/api/v1/vehicles/{vehicle_id}/orders` | Owner / Staff | Get service history for a vehicle. |
| `PATCH` | `/api/v1/vehicles/{vehicle_id}` | Owner / `ADMIN` | Edit vehicle specifications (`brand`, `model`, `production_year`, `vin`, plate). |
| `PATCH` | `/api/v1/vehicles/{vehicle_id}/inspection` | Staff | Update vehicle `mileage` and `next_inspection_date`. |
| `DELETE` | `/api/v1/vehicles/{vehicle_id}` | `ADMIN` | Delete vehicle (blocked with `409` if linked to appointments or orders). |

### Workstations (`src/workstations/router.py` — `/api/v1/workstations`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/workstations` | `ADMIN` | Create a new workshop bay. |
| `GET` | `/api/v1/workstations` | Staff | List all configured bays. |
| `PATCH` | `/api/v1/workstations/{station_id}` | `ADMIN` | Rename a bay. |
| `DELETE` | `/api/v1/workstations/{station_id}` | `ADMIN` | Delete an unused bay. |

### Appointments (`src/appointments/router.py` — `/api/v1/appointments`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/appointments/available-slots` | Authenticated | List future bookable time slots (`?date=&duration_minutes=`) with free bay counts. |
| `GET` | `/api/v1/appointments/dashboard` | `MANAGER`, `ADMIN` | Daily manager calendar metrics and per-bay occupancy (`?date=`). |
| `POST` | `/api/v1/appointments` | `CUSTOMER` | Book an appointment; auto-assigns a free workstation and triggers booking notifications. |
| `GET` | `/api/v1/appointments` | Authenticated | List appointments (scoped to owner for customers; filterable by `date`, `status`, `station_id`). |
| `GET` | `/api/v1/appointments/{appointment_id}` | Owner / Staff | Get a single appointment. |
| `PATCH` | `/api/v1/appointments/{appointment_id}/cancel` | `CUSTOMER` | Cancel own appointment if at least `CANCEL_CUTOFF_HOURS` (24h) remain. |
| `PATCH` | `/api/v1/appointments/{appointment_id}` | `MANAGER`, `ADMIN` | Confirm, reschedule, reassign workstation (with conflict check), or change status. |
| `POST` | `/api/v1/appointments/{appointment_id}/create-order` | `MANAGER`, `ADMIN` | Open a linked `ServiceOrder` at intake and sync vehicle mileage. |
| `DELETE` | `/api/v1/appointments/{appointment_id}` | `ADMIN` | Delete an appointment. |

### Service Orders & Photos (`src/orders/router.py` — `/api/v1/orders`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/orders` | Authenticated | List orders (own orders for customer, assigned for mechanic, all for manager/admin). |
| `GET` | `/api/v1/orders/my-tasks` | `MECHANIC` | Mechanic task dashboard with total active count, in-progress count, and status filter. |
| `GET` | `/api/v1/orders/{order_id}` | Owner / Assigned / Manager+ | View full order details and attached photos. |
| `PATCH` | `/api/v1/orders/{order_id}` | Staff | Update order. Mechanics can edit only `status` and `completion_note` on assigned orders. Only managers/admins can set `CANCELLED` (not after `PICKED_UP`); a cancelled order cannot change status and blocks time tracking, part issues and estimate changes. Triggers status-change notifications. |
| `DELETE` | `/api/v1/orders/{order_id}` | `ADMIN` | Delete unlinked order and remove associated photo files from disk. |
| `POST` | `/api/v1/orders/{order_id}/photos` | Assigned / Manager+ | Upload JPEG, PNG, or WEBP photo (max `MAX_PHOTO_SIZE_MB`). |
| `GET` | `/api/v1/orders/{order_id}/photos/{photo_id}/file` | Owner / Assigned / Manager+ | Download a stored order photo through an authenticated endpoint. |
| `DELETE` | `/api/v1/orders/{order_id}/photos/{photo_id}` | Assigned / Manager+ | Delete photo record and file from disk. |

### Parts Inventory (`src/inventory/router.py` — `/api/v1`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/parts` | `MANAGER`, `ADMIN` | Add a new spare part to the catalog. |
| `GET` | `/api/v1/parts` | Staff | List or search (`?query=`) parts by name or part number. |
| `GET` | `/api/v1/parts/summary` | `MANAGER`, `ADMIN` | Get catalog item count, total units in stock, and usage entry count. |
| `GET` | `/api/v1/parts/usage-history` | `MANAGER`, `ADMIN` | View chronological part usage history (`?part_id=&order_id=`). |
| `PATCH` | `/api/v1/parts/{part_id}` | `MANAGER`, `ADMIN` | Update part name, number, stock quantity, or unit price. |
| `DELETE` | `/api/v1/parts/{part_id}` | `ADMIN` | Delete an unused part from the catalog. |
| `POST` | `/api/v1/orders/{order_id}/parts` | Assigned / Manager+ | Issue part quantity to an order (atomically deducts stock, snapshots price, syncs `DRAFT` estimate). |
| `GET` | `/api/v1/orders/{order_id}/parts` | Owner / Assigned / Manager+ | List parts used in a specific order. |
| `DELETE` | `/api/v1/orders/{order_id}/parts/{order_part_id}` | `ADMIN` | Remove part usage from an order (restores stock and syncs `DRAFT` estimate). |

### Time Tracking (`src/time_tracking/router.py` — `/api/v1/time-entries`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/time-entries/start` | `MECHANIC` | Start work timer on an assigned order (`409` if already running). |
| `POST` | `/api/v1/time-entries/stop` | `MECHANIC` | Stop the currently active timer. |
| `GET` | `/api/v1/time-entries/active` | `MECHANIC` | Return the currently running timer, or `null`. |
| `GET` | `/api/v1/time-entries` | Staff | List time entries (own entries for mechanic; filterable by `user_id`, `order_id`, `date_from`, `date_to`). |
| `GET` | `/api/v1/time-entries/summary/by-order` | `MANAGER`, `ADMIN` | Aggregated minutes and entry counts grouped by service order. |
| `GET` | `/api/v1/time-entries/summary/by-mechanic` | `MANAGER`, `ADMIN` | Aggregated minutes and entry counts grouped by mechanic. |
| `PATCH` | `/api/v1/time-entries/{entry_id}` | `MANAGER`, `ADMIN` | Manually correct `start_time` or `end_time`. |
| `DELETE` | `/api/v1/time-entries/{entry_id}` | `ADMIN` | Delete a time entry. |

### Billing (`src/billing/router.py` — `/api/v1`)
| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/orders/{order_id}/estimate` | `MANAGER`, `ADMIN` | Generate a `DRAFT` 1:1 estimate (`parts_cost` summed from `OrderPart`). |
| `GET` | `/api/v1/orders/{order_id}/estimate` | Owner / Assigned / Manager+ | Retrieve the order estimate. |
| `PATCH` | `/api/v1/orders/{order_id}/estimate` | `MANAGER`, `ADMIN` | Edit `labor_cost` on a `DRAFT` or `REJECTED` estimate (blocked after acceptance). Revising a rejected estimate returns it to `DRAFT` for a new customer decision. |
| `PATCH` | `/api/v1/orders/{order_id}/estimate/decision` | Owner / `MANAGER` / `ADMIN` | Record `ACCEPTED` or `REJECTED` decision on a `DRAFT` estimate. |
| `DELETE` | `/api/v1/orders/{order_id}/estimate` | `ADMIN` | Delete an estimate. |
| `POST` | `/api/v1/orders/{order_id}/payments` | `MANAGER`, `ADMIN` | Log a cash, card, or bank transfer payment against an order. Requires an `ACCEPTED` estimate; the sum of payments cannot exceed the estimate total (also checked when an admin edits a payment). |
| `GET` | `/api/v1/orders/{order_id}/payments` | Owner / `MANAGER` / `ADMIN` | View payments, `total_paid`, `remaining_balance`, and `is_paid` status. |
| `PATCH` | `/api/v1/payments/{payment_id}` | `ADMIN` | Edit an existing payment record. |
| `DELETE` | `/api/v1/payments/{payment_id}` | `ADMIN` | Delete a payment record. |

---

## 9. Core System Functionality

### Authentication & Password Security
* **Argon2 Hashing:** Passwords are hashed and verified with `pwdlib.PasswordHash.recommended()` (Argon2).
* **Stateless JWTs:** Access tokens (default 30 min) and refresh tokens (default 7 days) include `sub` (UUID), `role`, `type` (`access` or `refresh`), `iat`, and `exp`. Every protected request re-checks the database to confirm the account still exists and `is_active` is `True`.
* **Single Push Device Rule:** Logging in via `/api/v1/auth/login/customer` with a `push_token` overwrites the customer's stored token so only the latest mobile device receives push notifications.

### Authorization (RBAC & Ownership)
* Role checks are enforced via `require_roles(...)` FastAPI dependencies distinguishing `CUSTOMER`, `MECHANIC`, `MANAGER`, and `ADMIN`.
* Resource-level ownership is enforced inside service functions: customers can only read/edit their own vehicles, appointments, orders, photos, estimates, and payments; mechanics can only update orders and timers assigned to them.

### Concurrency & Data Integrity
* **Booking Race Conditions:** Creating or rescheduling appointments locks `Workstation` rows with `SELECT ... FOR UPDATE` in deterministic order before checking overlaps (`existing.start_time < new_end AND existing.end_time > new_start`).
* **Atomic Stock Deduction:** Issuing or removing parts locks the `Part` row with `SELECT ... FOR UPDATE`, verifies sufficient stock, updates `stock_quantity`, inserts `OrderPart` with a price snapshot, and recalculates any `DRAFT` estimate in a single transaction.
* **Estimate Immutability:** Once an estimate is `ACCEPTED`, modifying the estimate or adding/removing parts on that order returns `409 Conflict`.
* **Foreign-Key Delete Protection:** Deleting accounts, vehicles, workstations, orders, or parts referenced by historical records returns `409 Conflict` instead of breaking referential integrity.

### Notifications & Reminder Scheduler
* **Stateless Delivery:** Notification history is intentionally not stored in the database. External delivery errors are logged without failing or rolling back API requests.
* **Event-Driven Alerts:** FastAPI `BackgroundTasks` send email + push notifications to customers (and emails to active managers) on new bookings, and email + push notifications to customers whenever a service order's status changes.
* **Daily Reminders:** `APScheduler` runs daily at `REMINDER_HOUR` to send reminders for `SCHEDULED` appointments happening the next day and for vehicles whose `next_inspection_date` matches `INSPECTION_REMINDER_DAYS`.
* **Local Fallback:** When `SMTP_HOST` or `FIREBASE_CREDENTIALS_PATH` is left empty, messages are logged to stdout instead of attempting external network calls.

### CORS & File Storage
* **CORS:** Configured in `src/main.py` using `CORS_ORIGINS` from `.env` with credentials, methods, and headers enabled for Flutter web clients.
* **Order Photos:** Uploaded images are validated by MIME type (`image/jpeg`, `image/png`, `image/webp`) and size (`MAX_PHOTO_SIZE_MB`), saved under `{UPLOAD_DIR}/orders/{order_id}/{uuid}.{ext}`, and served only through the authenticated download endpoint.