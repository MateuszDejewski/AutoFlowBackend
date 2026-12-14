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
