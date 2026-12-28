#Responsible for seeding the database: the initial admin (always) and, with --demo, a full set of demo/test data covering every model and state

import argparse
import asyncio
import datetime
import json
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.appointments.models import Appointment, AppointmentStatus
from src.billing.models import Estimate, EstimateStatus, Payment, PaymentMethod
from src.core.config import settings
from src.core.security import hash_password
from src.customers.models import Customer
from src.db import models as _models  # noqa: F401  (registers every mapper)
from src.db.session import AsyncSessionLocal
from src.inventory.models import OrderPart, Part
from src.orders.models import OrderPhoto, OrderPriority, OrderStatus, ServiceOrder
from src.time_tracking.models import TimeEntry
from src.users.models import User, UserRole
from src.vehicles.models import Vehicle
from src.workstations.models import Workstation

CREDENTIALS_FILE = Path(__file__).resolve().parents[2] / "example_accounts_credentials.json"

#Demo accounts: (first_name, last_name, email, password, extra)
DEMO_MANAGER = ("Marek", "Zieliński", "manager@example.com", "Manager#2026")
DEMO_MECHANICS = [
    ("Piotr", "Nowak", "mechanic1@example.com", "Mechanic1#2026"),
    ("Anna", "Wiśniewska", "mechanic2@example.com", "Mechanic2#2026"),
    ("Tomasz", "Kamiński", "mechanic3@example.com", "Mechanic3#2026"),
]
DEMO_INACTIVE_MECHANIC = ("Jan", "Dawny", "mechanic.inactive@example.com", "Inactive#2026")
#(first_name, last_name, phone, email, password, push_token)
DEMO_CUSTOMERS = [
    ("Katarzyna", "Lewandowska", "+48 500 100 001", "customer1@example.com", "Customer1#2026", "demo-push-token-customer-1"),
    ("Michał", "Wójcik", "+48 500 100 002", "customer2@example.com", "Customer2#2026", None),
    ("Agnieszka", "Kowalczyk", "+48 500 100 003", "customer3@example.com", "Customer3#2026", "demo-push-token-customer-3"),
    ("Paweł", "Szymański", "+48 500 100 004", "customer4@example.com", "Customer4#2026", None),
    ("Ewa", "Dąbrowska", "+48 500 100 005", "customer5@example.com", "Customer5#2026", "demo-push-token-customer-5"),
]
DEMO_INACTIVE_CUSTOMER = ("Zofia", "Nieaktywna", "+48 500 100 099", "customer.inactive@example.com", "Inactive#2026", None)

#(brand, model, year, vin, registration, mileage, inspection offset in days from today or None) - index = position in this list
DEMO_VEHICLES = [
    (0, "Toyota", "Corolla", 2018, "JTDKN3DU5J0000001", "WA 12345", 84500, 10),    #customer 1 - 3 vehicles
    (0, "Volkswagen", "Golf", 2015, "WVWZZZ1KZFW000002", "WA 23456", 142000, 3),
    (0, "Skoda", "Octavia", 2021, "TMBJJ7NE5M0000003", "WA 34567", 31200, 200),
    (1, "Ford", "Focus", 2012, "WF0XXXGCDXC000004", "KR 45678", 198000, -15),       #customer 2 - overdue inspection
    (2, "BMW", "320d", 2017, "WBA8E11030K000005", "GD 56789", 121000, 45),
    (3, "Audi", "A4", 2019, "WAUZZZF40KA000006", "PO 67890", 76000, 120),
    (3, "Renault", "Clio", 2010, "VF15R0G0H44000007", "PO 78901", None, None),      #no mileage / no inspection date
    (4, "Opel", "Astra", 2016, "W0LPD6EC5GG000008", "WR 89012", 109000, 14),
]

#(name, part_number, stock, unit_price)
DEMO_PARTS = [
    ("Filtr oleju", "FLT-OIL-001", 40, "29.90"), ("Filtr powietrza", "FLT-AIR-002", 35, "39.90"),
    ("Filtr kabinowy", "FLT-CAB-003", 30, "44.50"), ("Filtr paliwa", "FLT-FUE-004", 22, "69.00"),
    ("Olej silnikowy 5W-30 5L", "OIL-5W30-005", 25, "189.00"), ("Olej silnikowy 5W-40 5L", "OIL-5W40-006", 18, "199.00"),
    ("Olej przekładniowy 75W-90 1L", "OIL-GEAR-007", 12, "74.90"), ("Płyn chłodniczy G12 5L", "CLT-G12-008", 20, "59.90"),
    ("Płyn hamulcowy DOT4 1L", "BRK-FLD-009", 28, "32.00"), ("Płyn do spryskiwaczy 5L", "WSH-FLD-010", 50, "18.90"),
    ("Klocki hamulcowe przód", "BRK-PAD-F-011", 16, "159.00"), ("Klocki hamulcowe tył", "BRK-PAD-R-012", 14, "129.00"),
    ("Tarcze hamulcowe przód (komplet)", "BRK-DSC-F-013", 8, "329.00"), ("Tarcze hamulcowe tył (komplet)", "BRK-DSC-R-014", 6, "279.00"),
    ("Przewód hamulcowy elastyczny", "BRK-HSE-015", 10, "49.00"), ("Świeca zapłonowa", "IGN-SPK-016", 60, "24.50"),
    ("Cewka zapłonowa", "IGN-COL-017", 12, "139.00"), ("Świeca żarowa", "IGN-GLW-018", 24, "42.00"),
    ("Akumulator 60Ah", "ELC-BAT-60-019", 7, "389.00"), ("Akumulator 74Ah", "ELC-BAT-74-020", 5, "459.00"),
    ("Alternator", "ELC-ALT-021", 3, "799.00"), ("Rozrusznik", "ELC-STR-022", 3, "699.00"),
    ("Żarówka H7", "LGT-H7-023", 45, "27.00"), ("Żarówka H4", "LGT-H4-024", 40, "25.00"),
    ("Żarówka LED W5W", "LGT-W5W-025", 70, "12.50"), ("Zestaw rozrządu", "ENG-TMB-026", 9, "549.00"),
    ("Pompa wody", "ENG-WTP-027", 8, "219.00"), ("Termostat", "ENG-THR-028", 15, "89.00"),
    ("Pasek wielorowkowy", "ENG-BLT-029", 20, "64.00"), ("Rolka napinacza", "ENG-TNS-030", 14, "94.00"),
    ("Uszczelka pokrywy zaworów", "ENG-GSK-031", 11, "58.00"), ("Uszczelka pod głowicę", "ENG-HGS-032", 6, "249.00"),
    ("Amortyzator przedni", "SUS-SHK-F-033", 10, "299.00"), ("Amortyzator tylny", "SUS-SHK-R-034", 10, "249.00"),
    ("Sprężyna zawieszenia", "SUS-SPR-035", 8, "189.00"), ("Wahacz przedni", "SUS-ARM-036", 6, "259.00"),
    ("Łącznik stabilizatora", "SUS-STB-037", 26, "39.00"), ("Końcówka drążka kierowniczego", "STR-TRE-038", 18, "69.00"),
    ("Przegub homokinetyczny", "DRV-CVJ-039", 5, "329.00"), ("Sprzęgło (komplet)", "DRV-CLT-040", 4, "899.00"),
    ("Koło dwumasowe", "DRV-DMF-041", 0, "1890.00"),                                #out of stock
    ("Opona letnia 205/55 R16", "TYR-SUM-042", 16, "289.00"), ("Opona zimowa 205/55 R16", "TYR-WIN-043", 12, "319.00"),
    ("Opona całoroczna 195/65 R15", "TYR-ALL-044", 2, "269.00"),                  #low stock
    ("Zawór EGR", "EXH-EGR-045", 4, "649.00"), ("Sonda lambda", "EXH-LMB-046", 9, "249.00"),
    ("Katalizator", "EXH-CAT-047", 2, "1590.00"), ("Tłumik końcowy", "EXH-MUF-048", 5, "429.00"),
    ("Wycieraczki (komplet)", "ACC-WIP-049", 33, "59.00"), ("Sprężarka klimatyzacji", "ACC-ACC-050", 0, "1290.00"),  #out of stock
    ("Czynnik chłodniczy R134a 500g", "ACC-R134-051", 19, "79.00"),
]

def _dec(value: str | Decimal) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"))

async def seed_admin() -> None:
    email = settings.system_admin_email.strip().lower()
    async with AsyncSessionLocal() as session:
        existing = await session.scalar(select(User).where(User.email == email))
        if existing is not None:
            print(f"Admin account '{email}' already exists.")
            return

        admin = User(
            first_name="System",
            last_name="Admin",
            email=email,
            password_hash=hash_password(settings.system_admin_password),
            role=UserRole.ADMIN,
            is_active=True,
        )
        session.add(admin)
        await session.commit()
        print(f"Created initial admin account '{email}'.")

def _write_credentials_file() -> None:
    #Admin credentials come from the environment and are deliberately not written to this file
    def staff(role: str, accounts: list[tuple], active: bool = True) -> list[dict]:
        return [{"email": a[2], "password": a[3], "role": role, "name": f"{a[0]} {a[1]}", "is_active": active} for a in accounts]

    def customers(accounts: list[tuple], active: bool = True) -> list[dict]:
        return [{"email": a[3], "password": a[4], "role": "CUSTOMER", "name": f"{a[0]} {a[1]}", "is_active": active} for a in accounts]

    data = {
        "_note": "Demo/test accounts created by `python -m src.db.seed --demo`. Not for production use. The ADMIN account uses SYSTEM_ADMIN_EMAIL / SYSTEM_ADMIN_PASSWORD from the environment.",
        "manager": staff("MANAGER", [DEMO_MANAGER]),
        "mechanics": staff("MECHANIC", DEMO_MECHANICS),
        "customers": customers(DEMO_CUSTOMERS),
        "inactive_accounts": staff("MECHANIC", [DEMO_INACTIVE_MECHANIC], active=False) + customers([DEMO_INACTIVE_CUSTOMER], active=False),
    }
    CREDENTIALS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved demo credentials to '{CREDENTIALS_FILE}'.")

async def seed_demo_data() -> None:
    now = datetime.datetime.now(datetime.timezone.utc).replace(minute=0, second=0, microsecond=0)
    today = now.date()

    def at(days: int, hour: int = 9) -> datetime.datetime:
        return (now + datetime.timedelta(days=days)).replace(hour=hour)

    async with AsyncSessionLocal() as session:
        if await session.scalar(select(Customer).where(Customer.email == DEMO_CUSTOMERS[0][3])) is not None:
            print("Demo data already exists - skipping.")
            _write_credentials_file()
            return

        #Staff
        manager = User(first_name=DEMO_MANAGER[0], last_name=DEMO_MANAGER[1], email=DEMO_MANAGER[2], password_hash=hash_password(DEMO_MANAGER[3]), role=UserRole.MANAGER, is_active=True)
        mechanics = [
            User(first_name=m[0], last_name=m[1], email=m[2], password_hash=hash_password(m[3]), role=UserRole.MECHANIC, is_active=True)
            for m in DEMO_MECHANICS
        ]
        inactive_mechanic = User(first_name=DEMO_INACTIVE_MECHANIC[0], last_name=DEMO_INACTIVE_MECHANIC[1], email=DEMO_INACTIVE_MECHANIC[2], password_hash=hash_password(DEMO_INACTIVE_MECHANIC[3]), role=UserRole.MECHANIC, is_active=False)
        session.add_all([manager, inactive_mechanic, *mechanics])

        #Customers (last one is inactive)
        customers = [
            Customer(first_name=c[0], last_name=c[1], phone=c[2], email=c[3], password_hash=hash_password(c[4]), is_active=True, push_token=c[5])
            for c in DEMO_CUSTOMERS
        ]
        inactive_customer = Customer(first_name=DEMO_INACTIVE_CUSTOMER[0], last_name=DEMO_INACTIVE_CUSTOMER[1], phone=DEMO_INACTIVE_CUSTOMER[2], email=DEMO_INACTIVE_CUSTOMER[3], password_hash=hash_password(DEMO_INACTIVE_CUSTOMER[4]), is_active=False)
        session.add_all([*customers, inactive_customer])
        await session.flush()

        vehicles = [
            Vehicle(
                customer_id=customers[v[0]].id, brand=v[1], model=v[2], production_year=v[3], vin=v[4], registration_number=v[5],
                mileage=v[6], next_inspection_date=today + datetime.timedelta(days=v[7]) if v[7] is not None else None,
            )
            for v in DEMO_VEHICLES
        ]
        session.add_all(vehicles)

        stations = [Workstation(name=n) for n in ("Stanowisko 1 - Podnośnik", "Stanowisko 2 - Diagnostyka", "Stanowisko 3 - Opony")]
        session.add_all(stations)

        parts = [Part(name=p[0], part_number=p[1], stock_quantity=p[2], unit_price=_dec(p[3])) for p in DEMO_PARTS]
        session.add_all(parts)
        await session.flush()
        part_by_number = {p.part_number: p for p in parts}

        #Service orders: one per OrderStatus x OrderPriority combination and mechanic assignment (see notes in each tuple)
        #(vehicle idx, status, priority, mechanic idx|None, description, mileage, deadline offset|None, created days ago, completion_note)
        order_specs = [
            (0, OrderStatus.RECEIVED, OrderPriority.NORMAL, None, "Przegląd okresowy i wymiana oleju.", 84500, None, 0, None),
            (1, OrderStatus.IN_PROGRESS, OrderPriority.HIGH, 0, "Wymiana rozrządu i pompy wody.", 142000, 2, 3, None),
            (3, OrderStatus.IN_PROGRESS, OrderPriority.LOW, 1, "Wymiana klocków i płynu hamulcowego.", 198000, 7, 2, None),
            (4, OrderStatus.WAITING_FOR_PARTS, OrderPriority.HIGH, 1, "Wymiana sprzęgła - oczekiwanie na koło dwumasowe.", 121000, 10, 6, None),
            (5, OrderStatus.READY, OrderPriority.NORMAL, 2, "Wymiana amortyzatorów przednich.", 76000, 1, 5, "Amortyzatory wymienione, geometria ustawiona."),
            (7, OrderStatus.PICKED_UP, OrderPriority.NORMAL, 0, "Wymiana filtrów i świec zapłonowych.", 109000, None, 20, "Wykonano zgodnie ze zleceniem."),
            (6, OrderStatus.PICKED_UP, OrderPriority.LOW, 2, "Wymiana żarówek i wycieraczek.", 150000, None, 30, "Bez uwag."),
            (2, OrderStatus.CANCELLED, OrderPriority.NORMAL, None, "Naprawa klimatyzacji.", 31200, None, 8, "Klient zrezygnował po otrzymaniu kosztorysu."),
            (0, OrderStatus.RECEIVED, OrderPriority.HIGH, 2, "Awaria alternatora - auto nie odpala.", 84800, 1, 1, None),
            (2, OrderStatus.READY, OrderPriority.LOW, 0, "Sezonowa wymiana opon.", 31300, None, 4, "Opony zimowe wymienione na letnie."),
        ]
        orders: list[ServiceOrder] = []
        for spec in order_specs:
            vehicle = vehicles[spec[0]]
            created = now - datetime.timedelta(days=spec[7])
            done = spec[1] in (OrderStatus.READY, OrderStatus.PICKED_UP)
            orders.append(ServiceOrder(
                customer_id=vehicle.customer_id, vehicle_id=vehicle.id, mechanic_id=mechanics[spec[3]].id if spec[3] is not None else None,
                status=spec[1], priority=spec[2], description=spec[4], mileage_at_intake=spec[5],
                deadline=today + datetime.timedelta(days=spec[6]) if spec[6] is not None else None,
                created_at=created, completed_at=created + datetime.timedelta(days=1) if done else None, completion_note=spec[8],
            ))
        session.add_all(orders)
        await session.flush()

        #Appointments: every status; linked ones belong to the orders above, order index 6 is a walk-in (no appointment)
        #(vehicle idx, station idx, status, start offset days, hour, order idx|None, description)
        appointment_specs = [
            (4, 0, AppointmentStatus.REQUESTED, 5, 9, None, "Prośba o termin: diagnostyka silnika."),
            (5, 1, AppointmentStatus.SCHEDULED, 2, 10, None, "Wymiana oleju i filtrów."),
            (7, 2, AppointmentStatus.SCHEDULED, 0, 15, None, "Sprawdzenie hamulców."),
            (3, 0, AppointmentStatus.CANCELLED, 3, 11, None, "Klient odwołał wizytę."),
            (0, 0, AppointmentStatus.COMPLETED, 0, 8, 0, "Przegląd okresowy."),
            (1, 1, AppointmentStatus.COMPLETED, -3, 8, 1, "Rozrząd."),
            (3, 0, AppointmentStatus.COMPLETED, -2, 8, 2, "Hamulce."),
            (4, 1, AppointmentStatus.COMPLETED, -6, 8, 3, "Sprzęgło."),
            (5, 0, AppointmentStatus.COMPLETED, -5, 8, 4, "Amortyzatory."),
            (7, 1, AppointmentStatus.COMPLETED, -20, 8, 5, "Filtry i świece."),
            (2, 0, AppointmentStatus.COMPLETED, -8, 8, 7, "Klimatyzacja."),
            (0, 2, AppointmentStatus.COMPLETED, -1, 8, 8, "Awaria alternatora."),
            (2, 2, AppointmentStatus.COMPLETED, -4, 8, 9, "Wymiana opon."),
        ]
        for spec in appointment_specs:
            vehicle = vehicles[spec[0]]
            start = at(spec[3], spec[4])
            session.add(Appointment(
                customer_id=vehicle.customer_id, vehicle_id=vehicle.id, station_id=stations[spec[1]].id,
                order_id=orders[spec[5]].id if spec[5] is not None else None, status=spec[2], description=spec[6],
                start_time=start, end_time=start + datetime.timedelta(hours=2),
            ))

        #Parts issued to orders (stock is decremented like inventory.service.add_order_part does)
        #(order idx, part number, quantity, price override)
        order_part_specs = [
            (0, "OIL-5W30-005", 1, None), (0, "FLT-OIL-001", 1, None), (0, "FLT-AIR-002", 1, None),
            (1, "ENG-TMB-026", 1, None), (1, "ENG-WTP-027", 1, None), (1, "ENG-BLT-029", 1, None),
            (2, "BRK-PAD-F-011", 1, None), (2, "BRK-FLD-009", 2, None),
            (3, "DRV-CLT-040", 1, None),
            (4, "SUS-SHK-F-033", 2, None), (4, "SUS-STB-037", 2, None),
            (5, "FLT-OIL-001", 1, None), (5, "FLT-CAB-003", 1, None), (5, "IGN-SPK-016", 4, "22.00"),  #price snapshot differs from current price
            (6, "LGT-H7-023", 2, None), (6, "ACC-WIP-049", 1, None),
            (8, "ELC-ALT-021", 1, None),
            (9, "TYR-SUM-042", 4, None),
        ]
        parts_cost: dict[int, Decimal] = {}
        for order_idx, number, qty, price in order_part_specs:
            part = part_by_number[number]
            unit_price = _dec(price) if price is not None else part.unit_price
            part.stock_quantity = max(part.stock_quantity - qty, 0)
            session.add(OrderPart(order_id=orders[order_idx].id, part_id=part.id, quantity=qty, unit_price=unit_price, created_at=orders[order_idx].created_at + datetime.timedelta(hours=2)))
            parts_cost[order_idx] = parts_cost.get(order_idx, Decimal("0.00")) + unit_price * qty

        #Estimates: every status; parts_cost mirrors the parts issued above (order idx -> (labor cost, status))
        estimate_specs = {
            1: ("600.00", EstimateStatus.ACCEPTED), 2: ("150.00", EstimateStatus.DRAFT), 3: ("900.00", EstimateStatus.DRAFT),
            4: ("350.00", EstimateStatus.ACCEPTED), 5: ("120.00", EstimateStatus.ACCEPTED), 6: ("40.00", EstimateStatus.ACCEPTED),
            7: ("200.00", EstimateStatus.REJECTED), 9: ("160.00", EstimateStatus.ACCEPTED),
        }
        estimates: dict[int, Estimate] = {}
        for order_idx, (labor, estimate_status) in estimate_specs.items():
            labor_cost = _dec(labor)
            parts_total = _dec(parts_cost.get(order_idx, Decimal("0.00")))
            estimates[order_idx] = Estimate(order_id=orders[order_idx].id, labor_cost=labor_cost, parts_cost=parts_total, total=labor_cost + parts_total, status=estimate_status)
        session.add_all(estimates.values())

        #Payments: every method; partial (order 4), full in instalments (5), full single (6, 9)
        payment_specs = [
            (4, _dec("500.00"), PaymentMethod.CARD, 0),
            (5, _dec("200.00"), PaymentMethod.CASH, 19),
            (5, estimates[5].total - _dec("200.00"), PaymentMethod.CARD, 18),
            (6, estimates[6].total, PaymentMethod.TRANSFER, 29),
            (9, estimates[9].total, PaymentMethod.CASH, 3),
        ]
        for order_idx, amount, method, days_ago in payment_specs:
            session.add(Payment(order_id=orders[order_idx].id, amount=amount, method=method, paid_at=now - datetime.timedelta(days=days_ago)))

        #Time entries: finished ones plus exactly one active (open) entry for mechanic 1 on order 1 (only one open entry per user is allowed)
        time_specs = [
            (0, 1, now - datetime.timedelta(days=3, hours=-1), now - datetime.timedelta(days=3, hours=-4)),
            (0, 1, now - datetime.timedelta(days=2, hours=-1), now - datetime.timedelta(days=2, hours=-5)),
            (0, 1, now - datetime.timedelta(hours=2), None),
            (1, 2, now - datetime.timedelta(days=2, hours=-1), now - datetime.timedelta(days=2, hours=-3)),
            (1, 3, now - datetime.timedelta(days=5), now - datetime.timedelta(days=5, hours=-3)),
            (2, 4, now - datetime.timedelta(days=4, hours=-1), now - datetime.timedelta(days=4, hours=-4)),
            (0, 5, now - datetime.timedelta(days=19), now - datetime.timedelta(days=19, hours=-2)),
            (2, 6, now - datetime.timedelta(days=29), now - datetime.timedelta(days=29, hours=-1)),
            (2, 8, now - datetime.timedelta(days=1), now - datetime.timedelta(days=1, hours=-2)),
            (0, 9, now - datetime.timedelta(days=3), now - datetime.timedelta(days=3, hours=-1)),
        ]
        for mechanic_idx, order_idx, start, end in time_specs:
            session.add(TimeEntry(user_id=mechanics[mechanic_idx].id, order_id=orders[order_idx].id, start_time=start, end_time=end))

        await session.commit()

    _write_credentials_file()
    print(f"Created demo data: {len(customers)} customers (+1 inactive), {len(mechanics)} mechanics (+1 inactive), 1 manager, {len(vehicles)} vehicles, {len(stations)} workstations, {len(parts)} parts, {len(orders)} orders.")

async def main(demo: bool) -> None:
    await seed_admin()
    if demo:
        await seed_demo_data()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the database with the initial admin and, optionally, demo data.")
    parser.add_argument("--demo", action="store_true", help="also create demo/test data (customers, mechanics, vehicles, appointments, orders, parts, ...) and write example_accounts_credentials.json")
    asyncio.run(main(parser.parse_args().demo))
