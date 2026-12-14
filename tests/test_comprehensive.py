#Responsible for comprehensive integration tests verifying all API routes, RBAC rules, business workflows, and reminder jobs

import datetime
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.customers.models import Customer
from src.notifications import email_client, push_client
from src.notifications import service as notifications_service

def _future_local_datetime(days_ahead: int, hour: int = 10, minute: int = 0) -> datetime.datetime:
    tz = ZoneInfo(settings.workshop_timezone)
    target_date = datetime.datetime.now(tz).date() + datetime.timedelta(days=days_ahead)

    return datetime.datetime(target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=tz)

async def test_health_and_authentication_flows(client: AsyncClient, db_session: AsyncSession, seed_actors: dict) -> None:
    health_resp = await client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json() == {"status": "ok"}

    register_payload = {
        "first_name": "Katarzyna",
        "last_name": "Zielinska",
        "phone": "+48500111222",
        "email": "katarzyna@test.com",
        "password": "Password123!",
    }
    reg_resp = await client.post("/api/v1/auth/register", json=register_payload)
    assert reg_resp.status_code == 201
    new_customer_id = uuid.UUID(reg_resp.json()["id"])

    dup_reg = await client.post("/api/v1/auth/register", json=register_payload)
    assert dup_reg.status_code == 409

    bad_login = await client.post(
        "/api/v1/auth/login/customer",
        json={"email": "katarzyna@test.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    login_1 = await client.post(
        "/api/v1/auth/login/customer",
        json={"email": "katarzyna@test.com", "password": "Password123!", "push_token": "device-token-1"},
    )
    assert login_1.status_code == 200
    assert login_1.json()["role"] == "CUSTOMER"

    login_2 = await client.post(
        "/api/v1/auth/login/customer",
        json={"email": "katarzyna@test.com", "password": "Password123!", "push_token": "device-token-2"},
    )
    assert login_2.status_code == 200
    customer_record = await db_session.get(Customer, new_customer_id)
    assert customer_record is not None
    await db_session.refresh(customer_record)
    assert customer_record.push_token == "device-token-2"

    refresh_resp = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login_2.json()["refresh_token"]},
    )
    assert refresh_resp.status_code == 200
    assert refresh_resp.json()["role"] == "CUSTOMER"

    wrong_type_refresh = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login_2.json()["access_token"]},
    )
    assert wrong_type_refresh.status_code == 401

    staff_login = await client.post(
        "/api/v1/auth/login/staff",
        json={"email": "manager@test.com", "password": "Password123!"},
    )
    assert staff_login.status_code == 200
    assert staff_login.json()["role"] == "MANAGER"

    bad_staff_login = await client.post(
        "/api/v1/auth/login/staff",
        json={"email": "manager@test.com", "password": "WrongPassword!"},
    )
    assert bad_staff_login.status_code == 401

async def test_admin_user_and_customer_management(client: AsyncClient, seed_actors: dict) -> None:
    #Managers may read the employee list (to assign mechanics); mechanics may not
    forbidden_list = await client.get("/api/v1/admin/employees", headers=seed_actors["mechanic"]["headers"])
    assert forbidden_list.status_code == 403

    create_emp = await client.post(
        "/api/v1/admin/employees",
        headers=seed_actors["admin"]["headers"],
        json={
            "first_name": "Tomasz",
            "last_name": "Nowicki",
            "email": "tomasz@test.com",
            "password": "Password123!",
            "role": "MECHANIC",
        },
    )
    assert create_emp.status_code == 201
    emp_id = create_emp.json()["id"]

    dup_emp = await client.post(
        "/api/v1/admin/employees",
        headers=seed_actors["admin"]["headers"],
        json={
            "first_name": "Tomasz",
            "last_name": "Duplicate",
            "email": "tomasz@test.com",
            "password": "Password123!",
            "role": "MECHANIC",
        },
    )
    assert dup_emp.status_code == 409

    list_emp = await client.get("/api/v1/admin/employees", headers=seed_actors["admin"]["headers"])
    assert list_emp.status_code == 200
    assert len(list_emp.json()) == 4

    edit_emp = await client.patch(
        f"/api/v1/admin/employees/{emp_id}",
        headers=seed_actors["admin"]["headers"],
        json={"first_name": "Tomek", "role": "MANAGER"},
    )
    assert edit_emp.status_code == 200
    assert edit_emp.json()["first_name"] == "Tomek"
    assert edit_emp.json()["role"] == "MANAGER"

    self_demote = await client.patch(
        f"/api/v1/admin/employees/{seed_actors['admin']['id']}",
        headers=seed_actors["admin"]["headers"],
        json={"role": "MANAGER"},
    )
    assert self_demote.status_code == 400

    self_deactivate = await client.patch(
        f"/api/v1/admin/employees/{seed_actors['admin']['id']}/status",
        headers=seed_actors["admin"]["headers"],
        json={"is_active": False},
    )
    assert self_deactivate.status_code == 400

    deactivate_emp = await client.patch(
        f"/api/v1/admin/employees/{emp_id}/status",
        headers=seed_actors["admin"]["headers"],
        json={"is_active": False},
    )
    assert deactivate_emp.status_code == 200
    assert deactivate_emp.json()["is_active"] is False

    blocked_staff_login = await client.post(
        "/api/v1/auth/login/staff",
        json={"email": "tomasz@test.com", "password": "Password123!"},
    )
    assert blocked_staff_login.status_code == 403

    self_delete = await client.delete(
        f"/api/v1/admin/employees/{seed_actors['admin']['id']}",
        headers=seed_actors["admin"]["headers"],
    )
    assert self_delete.status_code == 400

    delete_emp = await client.delete(
        f"/api/v1/admin/employees/{emp_id}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_emp.status_code == 204

    block_customer = await client.patch(
        f"/api/v1/admin/customers/{seed_actors['other_customer']['id']}/status",
        headers=seed_actors["admin"]["headers"],
        json={"is_active": False},
    )
    assert block_customer.status_code == 200
    assert block_customer.json()["is_active"] is False

    blocked_cust_login = await client.post(
        "/api/v1/auth/login/customer",
        json={"email": "other@test.com", "password": "Password123!"},
    )
    assert blocked_cust_login.status_code == 403

    edit_cust = await client.patch(
        f"/api/v1/customers/{seed_actors['other_customer']['id']}",
        headers=seed_actors["admin"]["headers"],
        json={"first_name": "Janusz", "is_active": True},
    )
    assert edit_cust.status_code == 200
    assert edit_cust.json()["first_name"] == "Janusz"

    delete_cust = await client.delete(
        f"/api/v1/customers/{seed_actors['other_customer']['id']}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_cust.status_code == 204

async def test_customer_profiles_search_and_vehicles(client: AsyncClient, seed_actors: dict) -> None:
    profile_resp = await client.get("/api/v1/customers/me", headers=seed_actors["customer"]["headers"])
    assert profile_resp.status_code == 200
    assert profile_resp.json()["email"] == "customer@test.com"

    update_profile = await client.patch(
        "/api/v1/customers/me",
        headers=seed_actors["customer"]["headers"],
        json={"phone": "+48600111999"},
    )
    assert update_profile.status_code == 200
    assert update_profile.json()["phone"] == "+48600111999"

    vehicle_payload = {
        "brand": "Volvo",
        "model": "XC60",
        "production_year": 2019,
        "vin": "YV1UZK2V1K1000101",
        "registration_number": "WI7K284",
    }
    create_veh = await client.post(
        "/api/v1/vehicles",
        headers=seed_actors["customer"]["headers"],
        json=vehicle_payload,
    )
    assert create_veh.status_code == 201
    vehicle_id = create_veh.json()["id"]

    dup_vin = await client.post(
        "/api/v1/vehicles",
        headers=seed_actors["other_customer"]["headers"],
        json=vehicle_payload,
    )
    assert dup_vin.status_code == 409

    my_vehicles = await client.get("/api/v1/vehicles", headers=seed_actors["customer"]["headers"])
    assert my_vehicles.status_code == 200
    assert len(my_vehicles.json()) == 1

    other_vehicles = await client.get("/api/v1/vehicles", headers=seed_actors["other_customer"]["headers"])
    assert other_vehicles.status_code == 200
    assert len(other_vehicles.json()) == 0

    staff_vehicles = await client.get(
        f"/api/v1/vehicles?customer_id={seed_actors['customer']['id']}",
        headers=seed_actors["mechanic"]["headers"],
    )
    assert staff_vehicles.status_code == 200
    assert len(staff_vehicles.json()) == 1

    other_get = await client.get(f"/api/v1/vehicles/{vehicle_id}", headers=seed_actors["other_customer"]["headers"])
    assert other_get.status_code == 403

    owner_edit = await client.patch(
        f"/api/v1/vehicles/{vehicle_id}",
        headers=seed_actors["customer"]["headers"],
        json={"model": "XC60 D4"},
    )
    assert owner_edit.status_code == 200
    assert owner_edit.json()["model"] == "XC60 D4"

    other_edit = await client.patch(
        f"/api/v1/vehicles/{vehicle_id}",
        headers=seed_actors["other_customer"]["headers"],
        json={"model": "Hacked"},
    )
    assert other_edit.status_code == 403

    mechanic_edit_blocked = await client.patch(
        f"/api/v1/vehicles/{vehicle_id}",
        headers=seed_actors["mechanic"]["headers"],
        json={"model": "Blocked"},
    )
    assert mechanic_edit_blocked.status_code == 403

    admin_edit = await client.patch(
        f"/api/v1/vehicles/{vehicle_id}",
        headers=seed_actors["admin"]["headers"],
        json={"model": "XC60 B5"},
    )
    assert admin_edit.status_code == 200

    cust_inspection_blocked = await client.patch(
        f"/api/v1/vehicles/{vehicle_id}/inspection",
        headers=seed_actors["customer"]["headers"],
        json={"mileage": 95000},
    )
    assert cust_inspection_blocked.status_code == 403

    mech_inspection = await client.patch(
        f"/api/v1/vehicles/{vehicle_id}/inspection",
        headers=seed_actors["mechanic"]["headers"],
        json={"mileage": 95000, "next_inspection_date": "2027-05-15"},
    )
    assert mech_inspection.status_code == 200
    assert mech_inspection.json()["mileage"] == 95000
    assert mech_inspection.json()["next_inspection_date"] == "2027-05-15"

    for term in ("Nowak", "600111999", "WI7K284"):
        search_resp = await client.get(
            f"/api/v1/customers?query={term}",
            headers=seed_actors["mechanic"]["headers"],
        )
        assert search_resp.status_code == 200
        assert len(search_resp.json()) == 1
        assert search_resp.json()[0]["id"] == seed_actors["customer"]["id"]

    cust_search_blocked = await client.get("/api/v1/customers?query=Nowak", headers=seed_actors["customer"]["headers"])
    assert cust_search_blocked.status_code == 403

    get_cust_detail = await client.get(
        f"/api/v1/customers/{seed_actors['customer']['id']}",
        headers=seed_actors["manager"]["headers"],
    )
    assert get_cust_detail.status_code == 200
    assert len(get_cust_detail.json()["vehicles"]) == 1

    delete_cust_with_vehicle = await client.delete(
        f"/api/v1/customers/{seed_actors['customer']['id']}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_cust_with_vehicle.status_code == 409

    delete_veh = await client.delete(
        f"/api/v1/vehicles/{vehicle_id}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_veh.status_code == 204

async def test_workstations_and_appointment_scheduling(client: AsyncClient, seed_actors: dict) -> None:
    mgr_create_blocked = await client.post(
        "/api/v1/workstations",
        headers=seed_actors["manager"]["headers"],
        json={"name": "Stanowisko 1"},
    )
    assert mgr_create_blocked.status_code == 403

    ws1 = await client.post(
        "/api/v1/workstations",
        headers=seed_actors["admin"]["headers"],
        json={"name": "Stanowisko 1"},
    )
    assert ws1.status_code == 201
    ws1_id = ws1.json()["id"]

    dup_ws = await client.post(
        "/api/v1/workstations",
        headers=seed_actors["admin"]["headers"],
        json={"name": "stanowisko 1"},
    )
    assert dup_ws.status_code == 409

    ws2 = await client.post(
        "/api/v1/workstations",
        headers=seed_actors["admin"]["headers"],
        json={"name": "Podnosnik 2"},
    )
    assert ws2.status_code == 201
    ws2_id = ws2.json()["id"]

    rename_ws2 = await client.patch(
        f"/api/v1/workstations/{ws2_id}",
        headers=seed_actors["admin"]["headers"],
        json={"name": "Podnosnik 2A"},
    )
    assert rename_ws2.status_code == 200
    assert rename_ws2.json()["name"] == "Podnosnik 2A"

    ws_list_staff = await client.get("/api/v1/workstations", headers=seed_actors["mechanic"]["headers"])
    assert ws_list_staff.status_code == 200
    assert len(ws_list_staff.json()) == 2

    ws_list_cust = await client.get("/api/v1/workstations", headers=seed_actors["customer"]["headers"])
    assert ws_list_cust.status_code == 403

    veh_resp = await client.post(
        "/api/v1/vehicles",
        headers=seed_actors["customer"]["headers"],
        json={
            "brand": "Toyota",
            "model": "Corolla",
            "production_year": 2021,
            "vin": "NMTBZ3BE00R000202",
            "registration_number": "KR4M912",
        },
    )
    vehicle_id = veh_resp.json()["id"]

    #A vehicle cannot have two overlapping appointments, so filling both workstations needs more vehicles
    extra_vehicle_ids = []
    for vin, registration in (("NMTBZ3BE00R000203", "KR4M913"), ("NMTBZ3BE00R000204", "KR4M914")):
        extra_resp = await client.post(
            "/api/v1/vehicles",
            headers=seed_actors["customer"]["headers"],
            json={"brand": "Toyota", "model": "Yaris", "production_year": 2020, "vin": vin, "registration_number": registration},
        )
        assert extra_resp.status_code == 201
        extra_vehicle_ids.append(extra_resp.json()["id"])
    second_vehicle_id, third_vehicle_id = extra_vehicle_ids

    slot_start = _future_local_datetime(days_ahead=5, hour=10, minute=0)
    target_date_str = slot_start.date().isoformat()

    slots_before = await client.get(
        f"/api/v1/appointments/available-slots?date={target_date_str}",
        headers=seed_actors["customer"]["headers"],
    )
    assert slots_before.status_code == 200
    assert len(slots_before.json()) > 0
    assert slots_before.json()[0]["free_workstations_count"] == 2

    past_booking = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={
            "vehicle_id": vehicle_id,
            "start_time": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)).isoformat(),
            "description": "Past slot",
        },
    )
    assert past_booking.status_code == 400

    foreign_vehicle_booking = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["other_customer"]["headers"],
        json={"vehicle_id": vehicle_id, "start_time": slot_start.isoformat(), "description": "Not my car"},
    )
    assert foreign_vehicle_booking.status_code == 403

    appt_1 = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={"vehicle_id": vehicle_id, "start_time": slot_start.isoformat(), "description": "Oil change"},
    )
    assert appt_1.status_code == 201
    appt_1_id = appt_1.json()["id"]

    appt_2 = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={"vehicle_id": second_vehicle_id, "start_time": slot_start.isoformat(), "description": "Brake check"},
    )
    assert appt_2.status_code == 201
    appt_2_id = appt_2.json()["id"]
    assert appt_1.json()["station_id"] != appt_2.json()["station_id"]

    appt_3_conflict = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={"vehicle_id": third_vehicle_id, "start_time": slot_start.isoformat(), "description": "Full workshop"},
    )
    assert appt_3_conflict.status_code == 409
    assert appt_3_conflict.json()["detail"] == "No available workstation for the selected time slot."

    dashboard_resp = await client.get(
        f"/api/v1/appointments/dashboard?date={target_date_str}",
        headers=seed_actors["manager"]["headers"],
    )
    assert dashboard_resp.status_code == 200
    assert dashboard_resp.json()["appointments_today"] == 2
    assert dashboard_resp.json()["pending_acceptance"] == 2
    assert dashboard_resp.json()["active_workstations"] == 2

    cust_dashboard_blocked = await client.get(
        f"/api/v1/appointments/dashboard?date={target_date_str}",
        headers=seed_actors["customer"]["headers"],
    )
    assert cust_dashboard_blocked.status_code == 403

    confirm_appt = await client.patch(
        f"/api/v1/appointments/{appt_1_id}",
        headers=seed_actors["manager"]["headers"],
        json={
            "status": "SCHEDULED",
            "end_time": (slot_start + datetime.timedelta(minutes=90)).isoformat(),
        },
    )
    assert confirm_appt.status_code == 200
    assert confirm_appt.json()["status"] == "SCHEDULED"

    move_conflict = await client.patch(
        f"/api/v1/appointments/{appt_2_id}",
        headers=seed_actors["manager"]["headers"],
        json={"station_id": appt_1.json()["station_id"]},
    )
    assert move_conflict.status_code == 409

    list_filtered = await client.get(
        f"/api/v1/appointments?date={target_date_str}&status=SCHEDULED",
        headers=seed_actors["manager"]["headers"],
    )
    assert list_filtered.status_code == 200
    assert len(list_filtered.json()) == 1

    get_other_appt = await client.get(
        f"/api/v1/appointments/{appt_1_id}",
        headers=seed_actors["other_customer"]["headers"],
    )
    assert get_other_appt.status_code == 403

    cancel_future = await client.patch(
        f"/api/v1/appointments/{appt_2_id}/cancel",
        headers=seed_actors["customer"]["headers"],
    )
    assert cancel_future.status_code == 200
    assert cancel_future.json()["status"] == "CANCELLED"

    soon_start = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=6)).replace(microsecond=0)
    soon_appt = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={"vehicle_id": vehicle_id, "start_time": soon_start.isoformat(), "description": "Urgent"},
    )
    assert soon_appt.status_code == 201
    cancel_too_late = await client.patch(
        f"/api/v1/appointments/{soon_appt.json()['id']}/cancel",
        headers=seed_actors["customer"]["headers"],
    )
    assert cancel_too_late.status_code == 400

    delete_busy_ws = await client.delete(
        f"/api/v1/workstations/{ws1_id}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_busy_ws.status_code == 409

    ws3 = await client.post(
        "/api/v1/workstations",
        headers=seed_actors["admin"]["headers"],
        json={"name": "Temp Station"},
    )
    delete_free_ws = await client.delete(
        f"/api/v1/workstations/{ws3.json()['id']}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_free_ws.status_code == 204

    delete_appt = await client.delete(
        f"/api/v1/appointments/{appt_2_id}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_appt.status_code == 204

async def test_service_orders_photos_and_history(client: AsyncClient, seed_actors: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))

    await client.post(
        "/api/v1/workstations",
        headers=seed_actors["admin"]["headers"],
        json={"name": "Stanowisko 1"},
    )
    veh_resp = await client.post(
        "/api/v1/vehicles",
        headers=seed_actors["customer"]["headers"],
        json={
            "brand": "Audi",
            "model": "A4",
            "production_year": 2017,
            "vin": "WAUZZZ8K0HA000303",
            "registration_number": "GD3L992",
        },
    )
    vehicle_id = veh_resp.json()["id"]

    start_dt = _future_local_datetime(days_ahead=3, hour=9, minute=0)
    appt_resp = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={"vehicle_id": vehicle_id, "start_time": start_dt.isoformat(), "description": "Battery and alternator check"},
    )
    appt_id = appt_resp.json()["id"]

    order_resp = await client.post(
        f"/api/v1/appointments/{appt_id}/create-order",
        headers=seed_actors["manager"]["headers"],
        json={
            "mileage_at_intake": 143200,
            "priority": "HIGH",
            "mechanic_id": seed_actors["mechanic"]["id"],
            "deadline": (start_dt.date() + datetime.timedelta(days=1)).isoformat(),
        },
    )
    assert order_resp.status_code == 201
    order_id = order_resp.json()["id"]
    assert order_resp.json()["order_number"].startswith("SO-")
    assert order_resp.json()["description"] == "Battery and alternator check"

    dup_intake = await client.post(
        f"/api/v1/appointments/{appt_id}/create-order",
        headers=seed_actors["manager"]["headers"],
        json={"mileage_at_intake": 143200},
    )
    assert dup_intake.status_code == 409

    veh_after_intake = await client.get(f"/api/v1/vehicles/{vehicle_id}", headers=seed_actors["customer"]["headers"])
    assert veh_after_intake.json()["mileage"] == 143200

    tasks_resp = await client.get("/api/v1/orders/my-tasks", headers=seed_actors["mechanic"]["headers"])
    assert tasks_resp.status_code == 200
    assert tasks_resp.json()["total_tasks"] == 1
    assert tasks_resp.json()["in_progress_count"] == 0

    mech_priority_blocked = await client.patch(
        f"/api/v1/orders/{order_id}",
        headers=seed_actors["mechanic"]["headers"],
        json={"priority": "LOW"},
    )
    assert mech_priority_blocked.status_code == 403

    mech_progress = await client.patch(
        f"/api/v1/orders/{order_id}",
        headers=seed_actors["mechanic"]["headers"],
        json={"status": "IN_PROGRESS"},
    )
    assert mech_progress.status_code == 200
    assert mech_progress.json()["completed_at"] is None

    mech_ready = await client.patch(
        f"/api/v1/orders/{order_id}",
        headers=seed_actors["mechanic"]["headers"],
        json={"status": "READY", "completion_note": "Replaced battery and tested alternator."},
    )
    assert mech_ready.status_code == 200
    assert mech_ready.json()["completed_at"] is not None
    assert mech_ready.json()["completion_note"] == "Replaced battery and tested alternator."

    bad_photo = await client.post(
        f"/api/v1/orders/{order_id}/photos",
        headers=seed_actors["mechanic"]["headers"],
        files={"file": ("note.txt", b"not-an-image", "text/plain")},
    )
    assert bad_photo.status_code == 400

    photo_bytes = b"\xff\xd8\xff\xe0fake-jpeg-data"
    upload_photo = await client.post(
        f"/api/v1/orders/{order_id}/photos",
        headers=seed_actors["mechanic"]["headers"],
        files={"file": ("battery.jpg", photo_bytes, "image/jpeg")},
    )
    assert upload_photo.status_code == 201
    photo_id = upload_photo.json()["id"]
    photo_path = Path(upload_photo.json()["file_path"])
    assert photo_path.exists()

    download_photo = await client.get(
        f"/api/v1/orders/{order_id}/photos/{photo_id}/file",
        headers=seed_actors["customer"]["headers"],
    )
    assert download_photo.status_code == 200
    assert download_photo.content == photo_bytes

    other_download = await client.get(
        f"/api/v1/orders/{order_id}/photos/{photo_id}/file",
        headers=seed_actors["other_customer"]["headers"],
    )
    assert other_download.status_code == 403

    veh_history = await client.get(
        f"/api/v1/vehicles/{vehicle_id}/orders",
        headers=seed_actors["customer"]["headers"],
    )
    assert veh_history.status_code == 200
    assert len(veh_history.json()) == 1

    cust_history = await client.get(
        f"/api/v1/customers/{seed_actors['customer']['id']}/orders",
        headers=seed_actors["customer"]["headers"],
    )
    assert cust_history.status_code == 200
    assert len(cust_history.json()) == 1

    other_history = await client.get(
        f"/api/v1/customers/{seed_actors['customer']['id']}/orders",
        headers=seed_actors["other_customer"]["headers"],
    )
    assert other_history.status_code == 403

    delete_photo = await client.delete(
        f"/api/v1/orders/{order_id}/photos/{photo_id}",
        headers=seed_actors["mechanic"]["headers"],
    )
    assert delete_photo.status_code == 204
    assert not photo_path.exists()

    delete_order = await client.delete(
        f"/api/v1/orders/{order_id}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_order.status_code == 204

async def test_inventory_time_tracking_and_billing(client: AsyncClient, seed_actors: dict) -> None:
    await client.post(
        "/api/v1/workstations",
        headers=seed_actors["admin"]["headers"],
        json={"name": "Podnosnik 1"},
    )
    veh_resp = await client.post(
        "/api/v1/vehicles",
        headers=seed_actors["customer"]["headers"],
        json={
            "brand": "Skoda",
            "model": "Octavia",
            "production_year": 2018,
            "vin": "TMBJG7NE4J0000404",
            "registration_number": "PO2A650",
        },
    )
    start_dt = _future_local_datetime(days_ahead=4, hour=11, minute=0)
    appt_resp = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={"vehicle_id": veh_resp.json()["id"], "start_time": start_dt.isoformat(), "description": "Full service"},
    )
    order_resp = await client.post(
        f"/api/v1/appointments/{appt_resp.json()['id']}/create-order",
        headers=seed_actors["manager"]["headers"],
        json={"mileage_at_intake": 110000, "mechanic_id": seed_actors["mechanic"]["id"]},
    )
    order_id = order_resp.json()["id"]

    #Parts catalog CRUD
    part_resp = await client.post(
        "/api/v1/parts",
        headers=seed_actors["manager"]["headers"],
        json={"name": "Oil 5W-30 5L", "part_number": "MOT-8100-5L", "stock_quantity": 5, "unit_price": "180.00"},
    )
    assert part_resp.status_code == 201
    part_id = part_resp.json()["id"]

    dup_part = await client.post(
        "/api/v1/parts",
        headers=seed_actors["manager"]["headers"],
        json={"name": "Duplicate Oil", "part_number": "mot-8100-5l", "stock_quantity": 1, "unit_price": "100.00"},
    )
    assert dup_part.status_code == 409

    edit_part = await client.patch(
        f"/api/v1/parts/{part_id}",
        headers=seed_actors["manager"]["headers"],
        json={"unit_price": "189.00"},
    )
    assert edit_part.status_code == 200
    assert edit_part.json()["unit_price"] == "189.00"

    search_part = await client.get("/api/v1/parts?query=MOT-8100", headers=seed_actors["mechanic"]["headers"])
    assert search_part.status_code == 200
    assert len(search_part.json()) == 1

    #Issue parts and verify stock deduction
    issue_1 = await client.post(
        f"/api/v1/orders/{order_id}/parts",
        headers=seed_actors["mechanic"]["headers"],
        json={"part_id": part_id, "quantity": 2},
    )
    assert issue_1.status_code == 201
    assert issue_1.json()["line_total"] == "378.00"

    over_stock = await client.post(
        f"/api/v1/orders/{order_id}/parts",
        headers=seed_actors["mechanic"]["headers"],
        json={"part_id": part_id, "quantity": 10},
    )
    assert over_stock.status_code == 409

    inv_summary = await client.get("/api/v1/parts/summary", headers=seed_actors["manager"]["headers"])
    assert inv_summary.status_code == 200
    assert inv_summary.json()["catalog_items_count"] == 1
    assert inv_summary.json()["total_units_in_stock"] == 3
    assert inv_summary.json()["usage_entries_count"] == 1

    usage_hist = await client.get(
        f"/api/v1/parts/usage-history?order_id={order_id}",
        headers=seed_actors["manager"]["headers"],
    )
    assert usage_hist.status_code == 200
    assert len(usage_hist.json()) == 1

    order_parts_cust = await client.get(
        f"/api/v1/orders/{order_id}/parts",
        headers=seed_actors["customer"]["headers"],
    )
    assert order_parts_cust.status_code == 200
    assert len(order_parts_cust.json()) == 1

    delete_used_part = await client.delete(
        f"/api/v1/parts/{part_id}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_used_part.status_code == 409

    temp_part = await client.post(
        "/api/v1/parts",
        headers=seed_actors["manager"]["headers"],
        json={"name": "Washer", "part_number": "WSH-01", "stock_quantity": 10, "unit_price": "2.00"},
    )
    delete_unused_part = await client.delete(
        f"/api/v1/parts/{temp_part.json()['id']}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_unused_part.status_code == 204

    #Time tracking
    start_timer = await client.post(
        "/api/v1/time-entries/start",
        headers=seed_actors["mechanic"]["headers"],
        json={"order_id": order_id},
    )
    assert start_timer.status_code == 201
    entry_id = start_timer.json()["id"]

    active_timer = await client.get("/api/v1/time-entries/active", headers=seed_actors["mechanic"]["headers"])
    assert active_timer.status_code == 200
    assert active_timer.json()["id"] == entry_id

    dup_timer = await client.post(
        "/api/v1/time-entries/start",
        headers=seed_actors["mechanic"]["headers"],
        json={"order_id": order_id},
    )
    assert dup_timer.status_code == 409

    stop_timer = await client.post("/api/v1/time-entries/stop", headers=seed_actors["mechanic"]["headers"])
    assert stop_timer.status_code == 200
    assert stop_timer.json()["end_time"] is not None

    stop_again = await client.post("/api/v1/time-entries/stop", headers=seed_actors["mechanic"]["headers"])
    assert stop_again.status_code == 404

    adjusted_start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=90)
    adjusted_end = datetime.datetime.now(datetime.timezone.utc)
    bad_adjust = await client.patch(
        f"/api/v1/time-entries/{entry_id}",
        headers=seed_actors["manager"]["headers"],
        json={"start_time": adjusted_end.isoformat(), "end_time": adjusted_start.isoformat()},
    )
    assert bad_adjust.status_code == 400

    adjust_entry = await client.patch(
        f"/api/v1/time-entries/{entry_id}",
        headers=seed_actors["manager"]["headers"],
        json={"start_time": adjusted_start.isoformat(), "end_time": adjusted_end.isoformat()},
    )
    assert adjust_entry.status_code == 200
    assert adjust_entry.json()["duration_minutes"] == 90

    entries_list = await client.get(
        f"/api/v1/time-entries?order_id={order_id}",
        headers=seed_actors["manager"]["headers"],
    )
    assert entries_list.status_code == 200
    assert len(entries_list.json()) == 1

    order_time_summary = await client.get(
        f"/api/v1/time-entries/summary/by-order?order_id={order_id}",
        headers=seed_actors["manager"]["headers"],
    )
    assert order_time_summary.status_code == 200
    assert order_time_summary.json()[0]["total_minutes"] == 90

    mech_time_summary = await client.get(
        f"/api/v1/time-entries/summary/by-mechanic?user_id={seed_actors['mechanic']['id']}",
        headers=seed_actors["manager"]["headers"],
    )
    assert mech_time_summary.status_code == 200
    assert mech_time_summary.json()[0]["total_minutes"] == 90

    #Billing: estimates, draft sync, acceptance immutability, payments
    create_est = await client.post(
        f"/api/v1/orders/{order_id}/estimate",
        headers=seed_actors["manager"]["headers"],
        json={"labor_cost": "150.00"},
    )
    assert create_est.status_code == 201
    assert create_est.json()["parts_cost"] == "378.00"
    assert create_est.json()["total"] == "528.00"

    dup_est = await client.post(
        f"/api/v1/orders/{order_id}/estimate",
        headers=seed_actors["manager"]["headers"],
        json={"labor_cost": "100.00"},
    )
    assert dup_est.status_code == 409

    #Adding and removing a part while DRAFT recalculates estimate and restores stock
    issue_extra = await client.post(
        f"/api/v1/orders/{order_id}/parts",
        headers=seed_actors["mechanic"]["headers"],
        json={"part_id": part_id, "quantity": 1},
    )
    assert issue_extra.status_code == 201
    extra_order_part_id = issue_extra.json()["id"]

    est_synced_up = await client.get(
        f"/api/v1/orders/{order_id}/estimate",
        headers=seed_actors["customer"]["headers"],
    )
    assert est_synced_up.status_code == 200
    assert est_synced_up.json()["parts_cost"] == "567.00"
    assert est_synced_up.json()["total"] == "717.00"

    remove_extra = await client.delete(
        f"/api/v1/orders/{order_id}/parts/{extra_order_part_id}",
        headers=seed_actors["admin"]["headers"],
    )
    assert remove_extra.status_code == 204

    est_synced_back = await client.get(
        f"/api/v1/orders/{order_id}/estimate",
        headers=seed_actors["customer"]["headers"],
    )
    assert est_synced_back.json()["parts_cost"] == "378.00"

    edit_draft_est = await client.patch(
        f"/api/v1/orders/{order_id}/estimate",
        headers=seed_actors["manager"]["headers"],
        json={"labor_cost": "200.00"},
    )
    assert edit_draft_est.status_code == 200
    assert edit_draft_est.json()["total"] == "578.00"

    accept_est = await client.patch(
        f"/api/v1/orders/{order_id}/estimate/decision",
        headers=seed_actors["customer"]["headers"],
        json={"decision": "ACCEPTED"},
    )
    assert accept_est.status_code == 200
    assert accept_est.json()["status"] == "ACCEPTED"

    edit_accepted_blocked = await client.patch(
        f"/api/v1/orders/{order_id}/estimate",
        headers=seed_actors["manager"]["headers"],
        json={"labor_cost": "250.00"},
    )
    assert edit_accepted_blocked.status_code == 409

    add_part_after_accept = await client.post(
        f"/api/v1/orders/{order_id}/parts",
        headers=seed_actors["mechanic"]["headers"],
        json={"part_id": part_id, "quantity": 1},
    )
    assert add_part_after_accept.status_code == 409

    decide_twice_blocked = await client.patch(
        f"/api/v1/orders/{order_id}/estimate/decision",
        headers=seed_actors["customer"]["headers"],
        json={"decision": "REJECTED"},
    )
    assert decide_twice_blocked.status_code == 409

    pay_1 = await client.post(
        f"/api/v1/orders/{order_id}/payments",
        headers=seed_actors["manager"]["headers"],
        json={"amount": "200.00", "method": "CASH"},
    )
    assert pay_1.status_code == 201
    pay_1_id = pay_1.json()["id"]

    summary_partial = await client.get(
        f"/api/v1/orders/{order_id}/payments",
        headers=seed_actors["customer"]["headers"],
    )
    assert summary_partial.status_code == 200
    assert summary_partial.json()["is_paid"] is False
    assert summary_partial.json()["remaining_balance"] == "378.00"

    edit_pay_1 = await client.patch(
        f"/api/v1/payments/{pay_1_id}",
        headers=seed_actors["admin"]["headers"],
        json={"amount": "250.00", "method": "TRANSFER"},
    )
    assert edit_pay_1.status_code == 200
    assert edit_pay_1.json()["amount"] == "250.00"

    pay_2 = await client.post(
        f"/api/v1/orders/{order_id}/payments",
        headers=seed_actors["manager"]["headers"],
        json={"amount": "328.00", "method": "CARD"},
    )
    assert pay_2.status_code == 201

    summary_paid = await client.get(
        f"/api/v1/orders/{order_id}/payments",
        headers=seed_actors["manager"]["headers"],
    )
    assert summary_paid.status_code == 200
    assert summary_paid.json()["is_paid"] is True
    assert summary_paid.json()["remaining_balance"] == "0.00"

    delete_linked_order = await client.delete(
        f"/api/v1/orders/{order_id}",
        headers=seed_actors["admin"]["headers"],
    )
    assert delete_linked_order.status_code == 409

    #Admin cleanup routes for payment, estimate, and time entry
    assert (await client.delete(f"/api/v1/payments/{pay_1_id}", headers=seed_actors["admin"]["headers"])).status_code == 204
    assert (await client.delete(f"/api/v1/orders/{order_id}/estimate", headers=seed_actors["admin"]["headers"])).status_code == 204
    assert (await client.delete(f"/api/v1/time-entries/{entry_id}", headers=seed_actors["admin"]["headers"])).status_code == 204

async def test_notifications_and_scheduled_reminders(client: AsyncClient, seed_actors: dict) -> None:
    await client.post(
        "/api/v1/workstations",
        headers=seed_actors["admin"]["headers"],
        json={"name": "Stanowisko 1"},
    )
    veh_resp = await client.post(
        "/api/v1/vehicles",
        headers=seed_actors["customer"]["headers"],
        json={
            "brand": "BMW",
            "model": "Seria 3",
            "production_year": 2021,
            "vin": "WBA5R1C50KA000505",
            "registration_number": "WA99911",
        },
    )
    vehicle_id = veh_resp.json()["id"]

    #Booking notification: 1 email to customer + 1 email to manager, 1 push to customer
    email_client.send_email.reset_mock()
    push_client.send_push.reset_mock()

    tomorrow_start = _future_local_datetime(days_ahead=1, hour=10, minute=0)
    appt_resp = await client.post(
        "/api/v1/appointments",
        headers=seed_actors["customer"]["headers"],
        json={"vehicle_id": vehicle_id, "start_time": tomorrow_start.isoformat(), "description": "Inspection"},
    )
    assert appt_resp.status_code == 201
    appt_id = appt_resp.json()["id"]
    assert email_client.send_email.await_count == 2
    assert push_client.send_push.await_count == 1

    #Confirm appointment as SCHEDULED for tomorrow's reminder check
    await client.patch(
        f"/api/v1/appointments/{appt_id}",
        headers=seed_actors["manager"]["headers"],
        json={"status": "SCHEDULED"},
    )

    order_resp = await client.post(
        f"/api/v1/appointments/{appt_id}/create-order",
        headers=seed_actors["manager"]["headers"],
        json={"mileage_at_intake": 60000, "mechanic_id": seed_actors["mechanic"]["id"]},
    )
    order_id = order_resp.json()["id"]

    #Updating note without status change should not send notifications
    email_client.send_email.reset_mock()
    push_client.send_push.reset_mock()
    await client.patch(
        f"/api/v1/orders/{order_id}",
        headers=seed_actors["mechanic"]["headers"],
        json={"completion_note": "Work started"},
    )
    assert email_client.send_email.await_count == 0
    assert push_client.send_push.await_count == 0

    # Changing status to READY must trigger email + push
    await client.patch(
        f"/api/v1/orders/{order_id}",
        headers=seed_actors["mechanic"]["headers"],
        json={"status": "READY"},
    )
    assert email_client.send_email.await_count == 1
    assert push_client.send_push.await_count == 1

    #Upcoming appointment reminder job
    email_client.send_email.reset_mock()
    push_client.send_push.reset_mock()
    sent_appts = await notifications_service.send_upcoming_appointment_reminders()
    assert sent_appts == 1
    assert email_client.send_email.await_count == 1
    assert push_client.send_push.await_count == 1

    #Upcoming vehicle inspection reminder job
    tz = ZoneInfo(settings.workshop_timezone)
    reminder_days = settings.inspection_reminder_days[0]
    due_date = datetime.datetime.now(tz).date() + datetime.timedelta(days=reminder_days)
    await client.patch(
        f"/api/v1/vehicles/{vehicle_id}/inspection",
        headers=seed_actors["mechanic"]["headers"],
        json={"next_inspection_date": due_date.isoformat()},
    )

    email_client.send_email.reset_mock()
    push_client.send_push.reset_mock()
    sent_inspections = await notifications_service.send_upcoming_inspection_reminders()
    assert sent_inspections == 1
    assert email_client.send_email.await_count == 1
    assert push_client.send_push.await_count == 1