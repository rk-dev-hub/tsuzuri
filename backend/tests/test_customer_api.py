import re
from datetime import timedelta

import pytest

from app.core.timezone import jst_today
from app.models import CustomerLoginCode, Reservation
from app.services import mail
from tests.conftest import day_at, login


@pytest.fixture
def sent(monkeypatch):
    box: list[tuple[str, str]] = []
    monkeypatch.setattr(mail, "send_email", lambda to, subject, body, **kw: box.append((to, body)))
    return box


def _token(client, sent, email="hanako@example.com"):
    assert client.post("/api/customer/auth/request-code", json={"email": email}).status_code == 202
    code = re.search(r"\b(\d{6})\b", sent[-1][1]).group(1)
    res = client.post("/api/customer/auth/verify", json={"email": email, "code": code})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_unknown_email_gets_same_response_and_no_mail(client, db, shop, sent):
    assert client.post("/api/customer/auth/request-code", json={"email": "stranger@example.com"}).status_code == 202
    assert sent == []
    assert db.query(CustomerLoginCode).count() == 0


def test_code_is_hashed_and_wrong_code_fails(client, db, shop, sent):
    client.post("/api/customer/auth/request-code", json={"email": "hanako@example.com"})
    code = re.search(r"\b(\d{6})\b", sent[-1][1]).group(1)
    row = db.query(CustomerLoginCode).one()
    assert code not in row.code_hash
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert (
            client.post("/api/customer/auth/verify", json={"email": "hanako@example.com", "code": wrong}).status_code
            == 401
        )
    # 5 回間違えたら正しいコードでも通らない
    assert (
        client.post("/api/customer/auth/verify", json={"email": "hanako@example.com", "code": code}).status_code == 401
    )


def test_me_stores_and_tickets(client, shop, sent):
    headers = _token(client, sent)
    me = client.get("/api/customer/me", headers=headers).json()
    assert me["name"] == "山田 花子" and me["profile_completed"] is True
    stores = client.get("/api/customer/stores", headers=headers).json()
    assert [s["name"] for s in stores] == ["渋谷店"]
    tickets = client.get("/api/customer/tickets", headers=headers).json()
    assert tickets[0]["bookable_count"] == 10 and tickets[0]["plan_name"] == "10回券"
    assert client.put("/api/customer/me", headers=headers, json={}).status_code == 405


def test_other_store_is_404(client, make, shop, sent):
    other = make.store(name="新宿店")
    headers = _token(client, sent)
    assert client.get(f"/api/customer/stores/{other.id}", headers=headers).status_code == 404


def test_availability_range_and_booking(client, db, make, shop, sent):
    headers = _token(client, sent)
    store, plan = shop["store"].id, shop["plan"].id
    start, end = jst_today() + timedelta(days=1), jst_today() + timedelta(days=7)
    res = client.get(
        f"/api/customer/stores/{store}/availability/range",
        headers=headers,
        params={"from": start.isoformat(), "to": end.isoformat(), "ticket_plan_id": str(plan)},
    )
    assert res.status_code == 200
    days = res.json()["days"]
    assert len(days) == 7 and days[0]["slots"]
    assert days[0]["slots"][0].endswith("+09:00")
    too_long = client.get(
        f"/api/customer/stores/{store}/availability/range",
        headers=headers,
        params={"from": start.isoformat(), "to": (start + timedelta(days=14)).isoformat(), "ticket_plan_id": str(plan)},
    )
    assert too_long.status_code == 422
    slot = days[1]["slots"][0]  # 翌日の朝一はキャンセル期限（前日）を過ぎていることがあるので 2 日後
    booked = client.post(
        "/api/customer/reservations",
        headers=headers,
        json={"store_id": str(store), "start_at": slot, "ticket_plan_id": str(plan), "staff_id": None},
    )
    assert booked.status_code == 201, booked.text
    assert booked.json()["cancellable"] is True
    reservation = db.get(Reservation, booked.json()["id"])
    assert reservation.source == "web"
    # 同じお客様が同じ時間にもう 1 件は入れられない（担当が別でも）
    again = client.post(
        "/api/customer/reservations",
        headers=headers,
        json={"store_id": str(store), "start_at": slot, "ticket_plan_id": str(plan), "staff_id": None},
    )
    assert again.status_code == 409
    assert again.json()["detail"] == "この時間は予約できません。別の日時をお選びください"
    # 同じ枠を別のお客様が 2 人目のスタッフで埋めると、その枠は消える
    other = make.customer(shop["store"], name="田中 一郎", email="ichiro@example.com", phone="090-3333-4444")
    other_staff = shop["staff2"] if reservation.staff_id == shop["staff"].id else shop["staff"]
    db.add(
        Reservation(
            store_id=store,
            customer_id=other.id,
            staff_id=other_staff.id,
            customer_ticket_id=make.ticket(other, shop["plan"]).id,
            start_at=reservation.start_at,
            end_at=reservation.end_at,
            status="confirmed",
            source="phone",
        )
    )
    db.commit()
    third = client.post(
        "/api/customer/reservations",
        headers=headers,
        json={"store_id": str(store), "start_at": slot, "ticket_plan_id": str(plan), "staff_id": None},
    )
    assert third.status_code == 409
    assert third.json()["detail"] == "この時間は予約できません。別の日時をお選びください"
    cancelled = client.post(f"/api/customer/reservations/{booked.json()['id']}/cancel", headers=headers)
    assert cancelled.json()["status"] == "cancelled"
    listed = client.get("/api/customer/reservations", headers=headers).json()
    assert [r["status"] for r in listed] == ["cancelled"]


def test_cannot_cancel_someone_elses_reservation(client, make, db, shop, sent):
    stranger = make.customer(shop["store"], name="別の人", email="other@example.com", phone="090-0000-1111")
    t = make.ticket(stranger, shop["plan"])
    r = Reservation(
        store_id=shop["store"].id,
        customer_id=stranger.id,
        staff_id=shop["staff"].id,
        customer_ticket_id=t.id,
        start_at=day_at(jst_today() + timedelta(days=3), "10:00"),
        end_at=day_at(jst_today() + timedelta(days=3), "11:00"),
    )
    db.add(r)
    db.flush()
    headers = _token(client, sent)
    assert client.post(f"/api/customer/reservations/{r.id}/cancel", headers=headers).status_code == 404


def test_store_without_web_booking_is_hidden(client, db, shop, sent):
    shop["store"].web_booking_enabled = False
    db.flush()
    client.post("/api/customer/auth/request-code", json={"email": "hanako@example.com"})
    assert sent == []


def test_branding_is_public(client, shop):
    res = client.get("/api/customer/branding")
    assert res.json()["business_name"] == "Shiori" and res.json()["has_icon"] is False


def test_customer_api_rate_limit(client, shop, sent):
    headers = _token(client, sent)
    codes = [client.get("/api/customer/me", headers=headers).status_code for _ in range(121)]
    assert codes[-1] == 429 and codes[0] == 200


def test_staff_view_shows_linked_account(client, shop, sent):
    _token(client, sent)
    login(client, "staff@example.com")
    data = client.get(f"/api/customers/{shop['customer'].id}").json()
    assert data["account_email"] == "hanako@example.com"


def test_slots_respect_lead_time_and_shift(client, db, shop, sent):
    headers = _token(client, sent)
    today = jst_today()
    res = client.get(
        f"/api/customer/stores/{shop['store'].id}/availability",
        headers=headers,
        params={"date": today.isoformat(), "ticket_plan_id": str(shop["plan"].id)},
    )
    from app.core.timezone import now_jst

    for slot in res.json()["slots"]:
        assert slot >= (now_jst() + timedelta(minutes=120)).isoformat()[:16]
    tomorrow_slots = client.get(
        f"/api/customer/stores/{shop['store'].id}/availability",
        headers=headers,
        params={"date": (today + timedelta(days=1)).isoformat(), "ticket_plan_id": str(shop["plan"].id)},
    ).json()["slots"]
    assert tomorrow_slots[0].endswith("T09:00:00+09:00") and tomorrow_slots[-1].endswith("T20:00:00+09:00")
