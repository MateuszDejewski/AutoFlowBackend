#Responsible for integration tests of API conveniences used by the Flutter clients: /auth/me, manager access to the mechanic list, and denormalized display fields on orders and appointments

import datetime

from httpx import AsyncClient

async def test_auth_me_returns_profile_for_customer_and_staff(client: AsyncClient, seed_actors: dict) -> None:
    customer_resp = await client.get("/api/v1/auth/me", headers=seed_actors["customer"]["headers"])
    assert customer_resp.status_code == 200
    body = customer_resp.json()
    assert body["id"] == seed_actors["customer"]["id"]
    assert body["role"] == "CUSTOMER"
    assert body["first_name"] == "Piotr"
    assert body["phone"] == "+48600100200"

    mechanic_resp = await client.get("/api/v1/auth/me", headers=seed_actors["mechanic"]["headers"])
    assert mechanic_resp.status_code == 200
    body = mechanic_resp.json()
    assert body["id"] == seed_actors["mechanic"]["id"]
    assert body["role"] == "MECHANIC"
    assert body["last_name"] == "Mechanic"
    assert body["phone"] is None

    anonymous_resp = await client.get("/api/v1/auth/me")
    assert anonymous_resp.status_code in (401, 403)

async def test_manager_can_list_mechanics_but_mechanic_cannot(client: AsyncClient, seed_actors: dict) -> None:
    manager_resp = await client.get("/api/v1/admin/employees", headers=seed_actors["manager"]["headers"], params={"role": "MECHANIC"})
    assert manager_resp.status_code == 200
    employees = manager_resp.json()
    assert [e["id"] for e in employees] == [seed_actors["mechanic"]["id"]]

    all_resp = await client.get("/api/v1/admin/employees", headers=seed_actors["admin"]["headers"])
    assert all_resp.status_code == 200
    assert len(all_resp.json()) == 3

    mechanic_resp = await client.get("/api/v1/admin/employees", headers=seed_actors["mechanic"]["headers"])
    assert mechanic_resp.status_code == 403

    #Managers still cannot create employees
    create_resp = await client.post(
        "/api/v1/admin/employees",
        headers=seed_actors["manager"]["headers"],
        json={"first_name": "X", "last_name": "Y", "email": "x@test.com", "password": "Password123!", "role": "MECHANIC"},
    )
    assert create_resp.status_code == 403

async def test_appointment_and_order_responses_include_display_fields(client: AsyncClient, seed_actors: dict) -> None:
    station_a = (await client.post("/api/v1/workstations", headers=seed_actors["admin"]["headers"], json={"name": "Stanowisko A"})).json()
    station_b = (await client.post("/api/v1/workstations", headers=seed_actors["admin"]["headers"], json={"name": "Stanowisko B"})).json()

    vehicle = (
        await client.post(
            "/api/v1/vehicles",
            headers=seed_actors["customer"]["headers"],
            json={"brand": "Skoda", "model": "Octavia", "production_year": 2018, "vin": "TMBJJ7NE0J0000003", "registration_number": "po1234a"},
        )
    ).json()

    start = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=3)).replace(microsecond=0)
    book_resp = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={"vehicle_id": vehicle["id"], "start_time": start.isoformat(), "description": "Noise from suspension"},
    )
    assert book_resp.status_code == 201
    appointment = book_resp.json()
    assert appointment["customer_name"] == "Piotr Nowak"
    assert appointment["customer_phone"] == "+48600100200"
    assert appointment["vehicle_name"] == "Skoda Octavia"
    assert appointment["registration_number"] == "PO1234A"
    assert appointment["station_name"] == "Stanowisko A"

    #Moving to another station must be reflected in station_name of the response
    other_station_id = station_b["id"] if appointment["station_id"] == station_a["id"] else station_a["id"]
    move_resp = await client.patch(
        f"/api/v1/appointments/{appointment['id']}",
        headers=seed_actors["manager"]["headers"],
        json={"station_id": other_station_id, "status": "SCHEDULED"},
    )
    assert move_resp.status_code == 200
    moved = move_resp.json()
    assert moved["station_id"] == other_station_id
    assert moved["station_name"] == ("Stanowisko B" if other_station_id == station_b["id"] else "Stanowisko A")

    list_resp = await client.get("/api/v1/appointments", headers=seed_actors["manager"]["headers"])
    assert list_resp.status_code == 200
    assert list_resp.json()[0]["vehicle_name"] == "Skoda Octavia"

    get_resp = await client.get(f"/api/v1/appointments/{appointment['id']}", headers=seed_actors["customer"]["headers"])
    assert get_resp.status_code == 200
    assert get_resp.json()["customer_name"] == "Piotr Nowak"

    #Order created from the appointment carries appointment/station data; no mechanic yet
    order_resp = await client.post(
        f"/api/v1/appointments/{appointment['id']}/create-order",
        headers=seed_actors["manager"]["headers"],
        json={"mileage_at_intake": 120000, "priority": "HIGH"},
    )
    assert order_resp.status_code == 201
    order = order_resp.json()
    assert order["customer_name"] == "Piotr Nowak"
    assert order["vehicle_name"] == "Skoda Octavia"
    assert order["registration_number"] == "PO1234A"
    assert order["mechanic_name"] is None
    assert order["appointment_id"] == appointment["id"]
    assert order["station_name"] == moved["station_name"]
    assert order["appointment_start"] is not None

    #Assigning a mechanic must be visible immediately in the PATCH response
    assign_resp = await client.patch(
        f"/api/v1/orders/{order['id']}",
        headers=seed_actors["manager"]["headers"],
        json={"mechanic_id": seed_actors["mechanic"]["id"]},
    )
    assert assign_resp.status_code == 200
    assert assign_resp.json()["mechanic_name"] == "Mateusz Mechanic"

    tasks_resp = await client.get("/api/v1/orders/my-tasks", headers=seed_actors["mechanic"]["headers"])
    assert tasks_resp.status_code == 200
    task = tasks_resp.json()["orders"][0]
    assert task["customer_name"] == "Piotr Nowak"
    assert task["station_name"] == moved["station_name"]

    for url in ("/api/v1/orders", f"/api/v1/vehicles/{vehicle['id']}/orders", f"/api/v1/customers/{seed_actors['customer']['id']}/orders"):
        history_resp = await client.get(url, headers=seed_actors["customer"]["headers"])
        assert history_resp.status_code == 200, url
        assert history_resp.json()[0]["mechanic_name"] == "Mateusz Mechanic", url

async def test_vehicle_cannot_have_overlapping_appointments(client: AsyncClient, seed_actors: dict) -> None:
    for name in ("Stanowisko A", "Stanowisko B"):
        await client.post("/api/v1/workstations", headers=seed_actors["admin"]["headers"], json={"name": name})

    customer_headers = seed_actors["customer"]["headers"]
    vehicle = (
        await client.post(
            "/api/v1/vehicles",
            headers=customer_headers,
            json={"brand": "Fiat", "model": "Panda", "production_year": 2015, "vin": "ZFA31200000000005", "registration_number": "kr5555b"},
        )
    ).json()

    start = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=4)).replace(minute=0, second=0, microsecond=0)

    async def book(begin: datetime.datetime):
        return await client.post(
            "/api/v1/appointments",
            headers=customer_headers,
            json={"vehicle_id": vehicle["id"], "start_time": begin.isoformat(), "description": "Service"},
        )

    first = await book(start)
    assert first.status_code == 201

    #Another workstation is free, but the same vehicle cannot be booked twice for an overlapping time
    same_time = await book(start)
    assert same_time.status_code == 409
    assert same_time.json()["detail"] == "This vehicle already has an appointment during this time range."
    overlapping = await book(start + datetime.timedelta(minutes=30))
    assert overlapping.status_code == 409

    #Back-to-back appointments do not overlap
    later = await book(start + datetime.timedelta(hours=1))
    assert later.status_code == 201

    #A manager cannot move an appointment of the vehicle onto its other appointment
    move = await client.patch(
        f"/api/v1/appointments/{later.json()['id']}",
        headers=seed_actors["manager"]["headers"],
        json={"start_time": start.isoformat(), "end_time": (start + datetime.timedelta(hours=1)).isoformat()},
    )
    assert move.status_code == 409

    #After cancelling, the time range is free again
    cancel = await client.patch(f"/api/v1/appointments/{first.json()['id']}/cancel", headers=customer_headers)
    assert cancel.status_code == 200
    rebook = await book(start)
    assert rebook.status_code == 201

async def _create_order_for_customer(client: AsyncClient, seed_actors: dict, vin: str, registration: str, days_ahead: int) -> str:
    #Customer books a visit, the manager turns it into a service order assigned to the mechanic
    vehicle = (
        await client.post(
            "/api/v1/vehicles",
            headers=seed_actors["customer"]["headers"],
            json={"brand": "Opel", "model": "Astra", "production_year": 2017, "vin": vin, "registration_number": registration},
        )
    ).json()
    start = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days_ahead)).replace(minute=0, second=0, microsecond=0)
    appointment = (
        await client.post(
            "/api/v1/appointments",
            headers=seed_actors["customer"]["headers"],
            json={"vehicle_id": vehicle["id"], "start_time": start.isoformat(), "description": "Brakes"},
        )
    ).json()
    order_resp = await client.post(
        f"/api/v1/appointments/{appointment['id']}/create-order",
        headers=seed_actors["manager"]["headers"],
        json={"mileage_at_intake": 120000, "mechanic_id": seed_actors["mechanic"]["id"]},
    )
    assert order_resp.status_code == 201

    return order_resp.json()["id"]

async def test_rejected_estimate_can_be_revised_and_order_cancelled(client: AsyncClient, seed_actors: dict) -> None:
    await client.post("/api/v1/workstations", headers=seed_actors["admin"]["headers"], json={"name": "Stanowisko A"})
    order_id = await _create_order_for_customer(client, seed_actors, "W0L0AHL3500000006", "wa6666c", days_ahead=3)
    manager = seed_actors["manager"]["headers"]
    customer = seed_actors["customer"]["headers"]
    mechanic = seed_actors["mechanic"]["headers"]

    assert (await client.post(f"/api/v1/orders/{order_id}/estimate", headers=manager, json={"labor_cost": "900.00"})).status_code == 201
    reject = await client.patch(f"/api/v1/orders/{order_id}/estimate/decision", headers=customer, json={"decision": "REJECTED"})
    assert reject.json()["status"] == "REJECTED"

    #The manager revises the rejected estimate; it goes back to the customer as a new draft
    revise = await client.patch(f"/api/v1/orders/{order_id}/estimate", headers=manager, json={"labor_cost": "600.00"})
    assert revise.status_code == 200
    assert revise.json()["status"] == "DRAFT"
    assert revise.json()["total"] == "600.00"
    reject_again = await client.patch(f"/api/v1/orders/{order_id}/estimate/decision", headers=customer, json={"decision": "REJECTED"})
    assert reject_again.status_code == 200

    #The customer resigns: only a manager can cancel the order
    mechanic_cancel = await client.patch(f"/api/v1/orders/{order_id}", headers=mechanic, json={"status": "CANCELLED"})
    assert mechanic_cancel.status_code == 403
    cancel = await client.patch(f"/api/v1/orders/{order_id}", headers=manager, json={"status": "CANCELLED", "completion_note": "Customer resigned."})
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"
    assert cancel.json()["completed_at"] is None

    #A cancelled order is final and blocks further work
    reopen = await client.patch(f"/api/v1/orders/{order_id}", headers=manager, json={"status": "IN_PROGRESS"})
    assert reopen.status_code == 409
    assert (await client.patch(f"/api/v1/orders/{order_id}/estimate", headers=manager, json={"labor_cost": "500.00"})).status_code == 409
    assert (await client.patch(f"/api/v1/orders/{order_id}/estimate/decision", headers=customer, json={"decision": "ACCEPTED"})).status_code == 409
    assert (await client.post("/api/v1/time-entries/start", headers=mechanic, json={"order_id": order_id})).status_code == 409

    part = (
        await client.post(
            "/api/v1/parts",
            headers=manager,
            json={"name": "Brake pads", "part_number": "BP-001", "stock_quantity": 5, "unit_price": "120.00"},
        )
    ).json()
    issue = await client.post(f"/api/v1/orders/{order_id}/parts", headers=mechanic, json={"part_id": part["id"], "quantity": 1})
    assert issue.status_code == 409

    #It no longer counts as an active task of the mechanic, but the customer still sees it
    tasks = (await client.get("/api/v1/orders/my-tasks", headers=mechanic)).json()
    assert tasks["total_tasks"] == 0
    customer_orders = (await client.get("/api/v1/orders", headers=customer)).json()
    assert [o["status"] for o in customer_orders] == ["CANCELLED"]

async def test_picked_up_order_cannot_be_cancelled(client: AsyncClient, seed_actors: dict) -> None:
    await client.post("/api/v1/workstations", headers=seed_actors["admin"]["headers"], json={"name": "Stanowisko A"})
    order_id = await _create_order_for_customer(client, seed_actors, "W0L0AHL3500000007", "wa7777d", days_ahead=3)
    manager = seed_actors["manager"]["headers"]

    assert (await client.patch(f"/api/v1/orders/{order_id}", headers=manager, json={"status": "PICKED_UP"})).status_code == 200
    cancel = await client.patch(f"/api/v1/orders/{order_id}", headers=manager, json={"status": "CANCELLED"})
    assert cancel.status_code == 409
    assert cancel.json()["detail"] == "Picked-up service orders cannot be cancelled."

async def test_payments_cannot_exceed_accepted_estimate(client: AsyncClient, seed_actors: dict) -> None:
    await client.post("/api/v1/workstations", headers=seed_actors["admin"]["headers"], json={"name": "Stanowisko A"})
    order_id = await _create_order_for_customer(client, seed_actors, "W0L0AHL3500000008", "wa8888e", days_ahead=3)
    manager = seed_actors["manager"]["headers"]
    admin = seed_actors["admin"]["headers"]

    async def pay(amount: str):
        return await client.post(f"/api/v1/orders/{order_id}/payments", headers=manager, json={"amount": amount, "method": "CARD"})

    #No estimate yet, then a draft one: nothing to pay
    no_estimate = await pay("100.00")
    assert no_estimate.status_code == 409
    assert no_estimate.json()["detail"] == "Payments can only be registered after the estimate has been accepted."
    await client.post(f"/api/v1/orders/{order_id}/estimate", headers=manager, json={"labor_cost": "500.00"})
    assert (await pay("100.00")).status_code == 409

    await client.patch(f"/api/v1/orders/{order_id}/estimate/decision", headers=seed_actors["customer"]["headers"], json={"decision": "ACCEPTED"})

    first = await pay("300.00")
    assert first.status_code == 201
    too_much = await pay("200.01")
    assert too_much.status_code == 409
    assert too_much.json()["detail"] == "Payment exceeds the remaining balance of the order."
    assert (await pay("200.00")).status_code == 201

    #Editing a payment is checked against the other payments
    raise_first = await client.patch(f"/api/v1/payments/{first.json()['id']}", headers=admin, json={"amount": "300.01"})
    assert raise_first.status_code == 409
    lower_first = await client.patch(f"/api/v1/payments/{first.json()['id']}", headers=admin, json={"amount": "250.00"})
    assert lower_first.status_code == 200

    summary = (await client.get(f"/api/v1/orders/{order_id}/payments", headers=manager)).json()
    assert summary["total_paid"] == "450.00"
    assert summary["remaining_balance"] == "50.00"
    assert summary["is_paid"] is False
