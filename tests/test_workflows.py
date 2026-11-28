#Responsible for integration tests verifying RBAC, scheduling, inventory locking, time tracking, and billing workflows

import datetime

from httpx import AsyncClient

async def test_customer_cannot_edit_another_customers_vehicle(client: AsyncClient, seed_actors: dict) -> None:
    create_resp = await client.post(
        "/api/v1/vehicles",
        headers=seed_actors["customer"]["headers"],
        json={
            "brand": "Volvo",
            "model": "XC60",
            "production_year": 2019,
            "vin": "YV1UZK2V1K1000001",
            "registration_number": "KR8M204",
        },
    )
    assert create_resp.status_code == 201
    vehicle_id = create_resp.json()["id"]

    forbidden_resp = await client.patch(
        f"/api/v1/vehicles/{vehicle_id}",
        headers=seed_actors["other_customer"]["headers"],
        json={"model": "XC90"},
    )
    assert forbidden_resp.status_code == 403

    admin_resp = await client.patch(
        f"/api/v1/vehicles/{vehicle_id}",
        headers=seed_actors["admin"]["headers"],
        json={"model": "XC90"},
    )
    assert admin_resp.status_code == 200
    assert admin_resp.json()["model"] == "XC90"

async def test_appointment_double_booking_and_cancellation_cutoff(client: AsyncClient, seed_actors: dict) -> None:
    station_resp = await client.post(
        "/api/v1/workstations",
        headers=seed_actors["admin"]["headers"],
        json={"name": "Stanowisko 1"},
    )
    assert station_resp.status_code == 201

    vehicle_resp = await client.post(
        "/api/v1/vehicles",
        headers=seed_actors["customer"]["headers"],
        json={
            "brand": "Toyota",
            "model": "Corolla",
            "production_year": 2020,
            "vin": "NMTBZ3BE00R000002",
            "registration_number": "WA4K812",
        },
    )
    vehicle_id = vehicle_resp.json()["id"]

    #Too soon to cancel (12 hours ahead < 24h cutoff)
    soon_start = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=12)).replace(microsecond=0)
    book_resp = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={
            "vehicle_id": vehicle_id,
            "start_time": soon_start.isoformat(),
            "description": "Brake check",
        },
    )
    assert book_resp.status_code == 201
    appointment_id = book_resp.json()["id"]

    #Second booking on the same single workstation must fail with 409
    conflict_resp = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={
            "vehicle_id": vehicle_id,
            "start_time": soon_start.isoformat(),
            "description": "Duplicate slot",
        },
    )
    assert conflict_resp.status_code == 409

    #Cancelling within 24h must fail with 400
    cancel_resp = await client.patch(
        f"/api/v1/appointments/{appointment_id}/cancel",
        headers=seed_actors["customer"]["headers"],
    )
    assert cancel_resp.status_code == 400

async def test_full_order_inventory_timer_and_billing_flow(client: AsyncClient, seed_actors: dict) -> None:
    await client.post(
        "/api/v1/workstations",
        headers=seed_actors["admin"]["headers"],
        json={"name": "Podnosnik 2"},
    )

    vehicle_resp = await client.post(
        "/api/v1/vehicles",
        headers=seed_actors["customer"]["headers"],
        json={
            "brand": "Skoda",
            "model": "Octavia",
            "production_year": 2018,
            "vin": "TMBJG7NE4J0000003",
            "registration_number": "PO2A650",
        },
    )
    vehicle_id = vehicle_resp.json()["id"]

    future_start = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=3)).replace(microsecond=0)
    appt_resp = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={
            "vehicle_id": vehicle_id,
            "start_time": future_start.isoformat(),
            "description": "Oil and filter change",
        },
    )
    appointment_id = appt_resp.json()["id"]

    order_resp = await client.post(
        f"/api/v1/appointments/{appointment_id}/create-order",
        headers=seed_actors["manager"]["headers"],
        json={
            "mileage_at_intake": 112400,
            "priority": "NORMAL",
            "mechanic_id": seed_actors["mechanic"]["id"],
        },
    )
    assert order_resp.status_code == 201
    order_id = order_resp.json()["id"]

    # Parts catalog and stock validation
    part_resp = await client.post(
        "/api/v1/parts",
        headers=seed_actors["manager"]["headers"],
        json={
            "name": "Oil 5W-30 5L",
            "part_number": "MOT-8100-5L",
            "stock_quantity": 2,
            "unit_price": "189.00",
        },
    )
    assert part_resp.status_code == 201
    part_id = part_resp.json()["id"]

    issue_resp = await client.post(
        f"/api/v1/orders/{order_id}/parts",
        headers=seed_actors["mechanic"]["headers"],
        json={"part_id": part_id, "quantity": 2},
    )
    assert issue_resp.status_code == 201

    over_stock_resp = await client.post(
        f"/api/v1/orders/{order_id}/parts",
        headers=seed_actors["mechanic"]["headers"],
        json={"part_id": part_id, "quantity": 1},
    )
    assert over_stock_resp.status_code == 409

    #Single active timer enforcement
    start_1 = await client.post(
        "/api/v1/time-entries/start",
        headers=seed_actors["mechanic"]["headers"],
        json={"order_id": order_id},
    )
    assert start_1.status_code == 201

    start_2 = await client.post(
        "/api/v1/time-entries/start",
        headers=seed_actors["mechanic"]["headers"],
        json={"order_id": order_id},
    )
    assert start_2.status_code == 409

    stop_resp = await client.post(
        "/api/v1/time-entries/stop",
        headers=seed_actors["mechanic"]["headers"],
    )
    assert stop_resp.status_code == 200
    assert stop_resp.json()["end_time"] is not None

    #Estimate creation, acceptance, and immutability
    est_resp = await client.post(
        f"/api/v1/orders/{order_id}/estimate",
        headers=seed_actors["manager"]["headers"],
        json={"labor_cost": "150.00"},
    )
    assert est_resp.status_code == 201
    assert est_resp.json()["parts_cost"] == "378.00"
    assert est_resp.json()["total"] == "528.00"

    accept_resp = await client.patch(
        f"/api/v1/orders/{order_id}/estimate/decision",
        headers=seed_actors["customer"]["headers"],
        json={"decision": "ACCEPTED"},
    )
    assert accept_resp.status_code == 200
    assert accept_resp.json()["status"] == "ACCEPTED"

    edit_after_accept = await client.patch(
        f"/api/v1/orders/{order_id}/estimate",
        headers=seed_actors["manager"]["headers"],
        json={"labor_cost": "200.00"},
    )
    assert edit_after_accept.status_code == 409

    #Partial and final payments
    pay_1 = await client.post(
        f"/api/v1/orders/{order_id}/payments",
        headers=seed_actors["manager"]["headers"],
        json={"amount": "200.00", "method": "CASH"},
    )
    assert pay_1.status_code == 201

    summary_1 = await client.get(
        f"/api/v1/orders/{order_id}/payments",
        headers=seed_actors["manager"]["headers"],
    )
    assert summary_1.json()["is_paid"] is False
    assert summary_1.json()["remaining_balance"] == "328.00"

    pay_2 = await client.post(
        f"/api/v1/orders/{order_id}/payments",
        headers=seed_actors["manager"]["headers"],
        json={"amount": "328.00", "method": "CARD"},
    )
    assert pay_2.status_code == 201

    summary_2 = await client.get(
        f"/api/v1/orders/{order_id}/payments",
        headers=seed_actors["manager"]["headers"],
    )
    assert summary_2.json()["is_paid"] is True
    assert summary_2.json()["remaining_balance"] == "0.00"