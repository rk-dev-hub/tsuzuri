from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.timezone import jst_today
from app.models import NO_CUSTOMER_OVERLAP_CONSTRAINT, Reservation, ReservationStatus, TicketUsage, Visit
from tests.conftest import day_at, login, tomorrow


def _body(shop, start, **kw):
    return {
        "store_id": str(shop["store"].id),
        "customer_id": str(shop["customer"].id),
        "staff_id": str(kw.pop("staff", shop["staff"]).id),
        "customer_ticket_id": str(kw.pop("ticket", shop["ticket"]).id),
        "start_at": start.isoformat(),
        **kw,
    }


@pytest.fixture
def staff_client(client, shop):
    login(client, "staff@example.com")
    return client


def test_create_uses_plan_duration_and_flags_first_visit(staff_client, shop):
    res = staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:00"), source="phone"))
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["end_at"].startswith(f"{tomorrow().isoformat()}T11:00")
    assert data["source"] == "phone" and data["is_first_visit"] is True and data["plan_name"] == "10回券"


def test_overlap_same_staff_is_409_other_staff_ok(staff_client, make, shop):
    assert staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:00"))).status_code == 201
    customer2 = make.customer(shop["store"], name="田中 一郎")
    other_body = {
        **_body(shop, day_at(tomorrow(), "10:30"), ticket=make.ticket(customer2, shop["plan"])),
        "customer_id": str(customer2.id),
    }
    clash = staff_client.post("/api/reservations", json=other_body)
    assert clash.status_code == 409
    assert clash.json()["code"] == "overlap"
    other = staff_client.post("/api/reservations", json={**other_body, "staff_id": str(shop["staff2"].id)})
    assert other.status_code == 201
    adjacent = staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "11:00")))
    assert adjacent.status_code == 201


def test_same_customer_cannot_overlap_even_with_other_staff(staff_client, shop):
    first = staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:00")))
    assert first.status_code == 201
    clash = staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:30"), staff=shop["staff2"]))
    assert clash.status_code == 409
    assert clash.json()["code"] == "customer_overlap"
    adjacent = staff_client.post(
        "/api/reservations", json=_body(shop, day_at(tomorrow(), "11:00"), staff=shop["staff2"])
    )
    assert adjacent.status_code == 201
    # 時間を動かして重ねることもできない
    moved = staff_client.patch(
        f"/api/reservations/{adjacent.json()['id']}", json={"start_at": day_at(tomorrow(), "10:30").isoformat()}
    )
    assert moved.status_code == 409 and moved.json()["code"] == "customer_overlap"
    # キャンセルした予約とは重ねてよい
    assert (
        staff_client.patch(f"/api/reservations/{first.json()['id']}", json={"status": "cancelled"}).status_code == 200
    )
    again = staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:00"), staff=shop["staff2"]))
    assert again.status_code == 201


def test_customer_overlap_is_also_blocked_by_the_database(db, shop):
    def add(staff, hhmm):
        start = day_at(tomorrow(), hhmm)
        db.add(
            Reservation(
                store_id=shop["store"].id,
                customer_id=shop["customer"].id,
                staff_id=staff.id,
                customer_ticket_id=shop["ticket"].id,
                start_at=start,
                end_at=start + timedelta(hours=1),
                status="confirmed",
                source="phone",
            )
        )
        db.commit()

    add(shop["staff"], "10:00")
    with pytest.raises(IntegrityError) as exc:
        add(shop["staff2"], "10:30")
    assert NO_CUSTOMER_OVERLAP_CONSTRAINT in str(exc.value.orig)
    db.rollback()


def test_cannot_reserve_more_than_remaining(staff_client, make, shop):
    ticket = make.ticket(shop["customer"], shop["plan"], remaining_count=1, total_count=10)
    assert (
        staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:00"), ticket=ticket)).status_code
        == 201
    )
    res = staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "13:00"), ticket=ticket))
    assert res.status_code == 422 and res.json()["code"] == "ticket_no_remaining"


@pytest.mark.parametrize(
    ("when", "code"),
    [
        (lambda: day_at(jst_today() - timedelta(days=1), "10:00"), "past_date"),
        (lambda: day_at(tomorrow(), "23:30"), "outside_shift"),
    ],
)
def test_rule_violations(staff_client, shop, when, code):
    res = staff_client.post("/api/reservations", json=_body(shop, when()))
    assert res.status_code in (409, 422)
    assert res.json()["code"] in {code, "cross_midnight", "outside_shift"}


def test_ticket_expiring_before_reservation_is_refused(staff_client, make, shop):
    ticket = make.ticket(shop["customer"], shop["plan"], expires_at=tomorrow())
    res = staff_client.post(
        "/api/reservations", json=_body(shop, day_at(tomorrow() + timedelta(days=1), "10:00"), ticket=ticket)
    )
    assert res.json()["code"] == "ticket_expired"


def test_complete_creates_visit_and_consumes(staff_client, db, shop):
    start = day_at(jst_today(), "20:00")  # 当日の予約は時刻に関係なく完了にできる
    created = staff_client.post("/api/reservations", json=_body(shop, start))
    rid = created.json()["id"]
    res = staff_client.patch(f"/api/reservations/{rid}", json={"status": "completed"})
    assert res.status_code == 200, res.text
    db.refresh(shop["ticket"])
    assert shop["ticket"].remaining_count == 9
    visit = db.query(Visit).filter(Visit.reservation_id == rid).one()
    assert visit.total_amount == 5000
    # 完了した予約は時間を変えられない
    moved = staff_client.patch(f"/api/reservations/{rid}", json={"start_at": (start + timedelta(hours=1)).isoformat()})
    assert moved.json()["code"] == "terminal"
    # 管理者だけが戻せる
    assert staff_client.post(f"/api/reservations/{rid}/restore").status_code == 403


def test_future_reservation_cannot_be_completed(staff_client, shop):
    rid = staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:00"))).json()["id"]
    res = staff_client.patch(f"/api/reservations/{rid}", json={"status": "completed"})
    assert res.json()["code"] == "future"
    assert staff_client.patch(f"/api/reservations/{rid}", json={"status": "cancelled"}).json()["status"] == "cancelled"


def test_no_show_consumes_without_visit(staff_client, db, shop):
    rid = staff_client.post("/api/reservations", json=_body(shop, day_at(jst_today(), "19:00"))).json()["id"]
    res = staff_client.patch(f"/api/reservations/{rid}", json={"status": "no_show"})
    assert res.status_code == 200
    usage = db.query(TicketUsage).filter(TicketUsage.reservation_id == rid).one()
    assert usage.reason == "no_show" and usage.amount == 5000
    assert db.query(Visit).filter(Visit.reservation_id == rid).count() == 0


def test_move_and_change_staff(staff_client, shop):
    rid = staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:00"))).json()["id"]
    res = staff_client.patch(
        f"/api/reservations/{rid}",
        json={"start_at": day_at(tomorrow(), "14:00").isoformat(), "staff_id": str(shop["staff2"].id)},
    )
    assert res.status_code == 200
    assert res.json()["staff_name"] == "鈴木"
    assert res.json()["end_at"].startswith(f"{tomorrow().isoformat()}T15:00")


def test_status_and_time_cannot_change_together(staff_client, shop):
    rid = staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:00"))).json()["id"]
    res = staff_client.patch(
        f"/api/reservations/{rid}", json={"status": "cancelled", "start_at": day_at(tomorrow(), "12:00").isoformat()}
    )
    assert res.status_code == 422


def test_walk_in_consumes_fefo(staff_client, db, make, shop):
    later = shop["ticket"]
    sooner = make.ticket(shop["customer"], shop["plan"], expires_at=jst_today() + timedelta(days=5))
    res = staff_client.post(
        "/api/visits",
        json={
            "store_id": str(shop["store"].id),
            "customer_id": str(shop["customer"].id),
            "staff_id": str(shop["staff"].id),
            "ticket_plan_id": str(shop["plan"].id),
        },
    )
    assert res.status_code == 201, res.text
    db.refresh(sooner)
    db.refresh(later)
    assert (sooner.remaining_count, later.remaining_count) == (9, 10)


def test_day_summary_counts(staff_client, shop):
    staff_client.post("/api/reservations", json=_body(shop, day_at(tomorrow(), "10:00")))
    data = staff_client.get("/api/reservations/day-summary", params={"date": tomorrow().isoformat()}).json()
    assert data["reservation_count"] == 1
    sato = next(s for s in data["staff"] if s["name"] == "佐藤")
    assert sato["booked_minutes"] == 60 and sato["available_minutes"] == 12 * 60


def test_reservation_status_values(db, shop):
    assert {s.value for s in ReservationStatus} == {"confirmed", "completed", "cancelled", "no_show"}
