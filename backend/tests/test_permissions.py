from datetime import timedelta

from app.core.timezone import jst_today
from tests.conftest import login


def test_staff_sees_only_own_store(client, make, shop):
    other = make.store(name="新宿店")
    other_customer = make.customer(other, name="他店のお客様")
    login(client, "staff@example.com")
    assert client.get(f"/api/customers/{other_customer.id}").status_code == 404
    assert client.get("/api/customers", params={"store_id": str(other.id)}).status_code == 404
    names = [c["name"] for c in client.get("/api/customers").json()["items"]]
    assert "他店のお客様" not in names and "山田 花子" in names
    assert [s["name"] for s in client.get("/api/stores").json()] == ["渋谷店"]


def test_admin_only_endpoints(client, shop):
    login(client, "staff@example.com")
    assert client.post("/api/stores", json={"name": "新店"}).status_code == 403
    assert (
        client.post(
            "/api/ticket-plans",
            json={
                "store_id": str(shop["store"].id),
                "name": "x",
                "total_count": 1,
                "price": 1,
                "duration_minutes": 60,
            },
        ).status_code
        == 403
    )
    assert client.get("/api/audit-logs").status_code == 403
    assert client.get("/api/business-settings").status_code == 403


def test_admin_can_manage_all_stores(client, make, shop):
    other = make.store(name="新宿店")
    make.customer(other, name="他店のお客様")
    login(client, "admin@example.com")
    res = client.get("/api/customers", params={"store_id": str(other.id)})
    assert [c["name"] for c in res.json()["items"]] == ["他店のお客様"]


def test_customer_token_cannot_call_staff_api(client, shop):
    from app.core.security import create_token

    token = create_token(shop["customer"].id, "customer", expires=timedelta(days=1))
    assert client.get("/api/customers", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_staff_session_cannot_call_customer_api(client, shop):
    login(client, "staff@example.com")
    session = client.cookies.get("tsuzuri_session")
    assert client.get("/api/customer/me", headers={"Authorization": f"Bearer {session}"}).status_code == 401


def test_other_store_reservation_is_404(client, make, shop):
    other = make.store(name="新宿店")
    staff = make.user(other)
    customer = make.customer(other)
    plan = make.plan(other)
    ticket = make.ticket(customer, plan)
    login(client, "admin@example.com")
    res = client.post(
        "/api/reservations",
        json={
            "store_id": str(other.id),
            "customer_id": str(customer.id),
            "staff_id": str(staff.id),
            "customer_ticket_id": str(ticket.id),
            "start_at": f"{(jst_today() + timedelta(days=1)).isoformat()}T10:00:00+09:00",
        },
    )
    assert res.status_code == 201
    client.post("/api/auth/logout")
    login(client, "staff@example.com")
    assert client.get(f"/api/reservations/{res.json()['id']}").status_code == 404


def test_staff_can_edit_own_shift_only(client, shop):
    login(client, "staff@example.com")
    body = {"mon": {"open": "10:00", "close": "18:00"}, "sun": None}
    assert client.put(f"/api/users/{shop['staff'].id}/weekly-shift", json=body).status_code == 200
    assert client.put(f"/api/users/{shop['staff2'].id}/weekly-shift", json=body).status_code == 403


def test_admin_cannot_demote_self(client, shop):
    login(client, "admin@example.com")
    res = client.patch(f"/api/users/{shop['admin'].id}", json={"is_active": False})
    assert res.status_code == 422
