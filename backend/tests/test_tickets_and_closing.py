from datetime import timedelta

import pytest

from app.core.amounts import deferred_amount
from app.core.timezone import jst_today
from app.models import DailyClosing, Reservation, ReservationStatus, TicketStatus, TicketUsage, UsageReason
from app.services import closing, reports, tickets
from app.services.errors import ServiceError
from tests.conftest import day_at, login


@pytest.mark.parametrize(("price", "count"), [(10000, 3), (64000, 8), (39600, 10), (1, 7), (99999, 9)])
def test_consumption_sums_to_price(db, make, shop, price, count):
    plan = make.plan(shop["store"], total_count=count, price=price)
    ticket = make.ticket(shop["customer"], plan)
    total = sum(tickets.consume(db, ticket, reason=UsageReason.visit, as_of=jst_today()).amount for _ in range(count))
    assert total == price
    assert ticket.status == TicketStatus.completed
    with pytest.raises(ServiceError):
        tickets.consume(db, ticket, reason=UsageReason.visit, as_of=jst_today())


def test_deferred_amount_rounds_half_up():
    assert deferred_amount(100, 1, 8) == 13  # 12.5 → 13
    assert deferred_amount(100, 0, 8) == 0
    assert deferred_amount(100, 8, 8) == 100


def test_grant_snapshots_plan(client, db, shop):
    login(client, "staff@example.com")
    res = client.post(f"/api/customers/{shop['customer'].id}/tickets", json={"ticket_plan_id": str(shop["plan"].id)})
    assert res.status_code == 201
    shop["plan"].price = 99999
    db.flush()
    rows = client.get(f"/api/customers/{shop['customer'].id}/tickets").json()
    assert sorted(r["price_paid"] for r in rows) == [50000, 50000]
    newest = max(rows, key=lambda r: r["purchased_at"])
    assert newest["expires_at"] == (jst_today() + timedelta(days=90)).isoformat()


def test_grant_other_store_plan_is_refused(client, make, shop):
    other_plan = make.plan(make.store())
    login(client, "admin@example.com")
    res = client.post(f"/api/customers/{shop['customer'].id}/tickets", json={"ticket_plan_id": str(other_plan.id)})
    assert res.status_code == 404


def test_expire_keeps_reserved_counts(db, make, shop):
    ticket = make.ticket(shop["customer"], shop["plan"], remaining_count=4, expires_at=jst_today() - timedelta(days=1))
    db.add(
        Reservation(
            store_id=shop["store"].id,
            customer_id=shop["customer"].id,
            staff_id=shop["staff"].id,
            customer_ticket_id=ticket.id,
            start_at=day_at(jst_today() - timedelta(days=2), "10:00"),
            end_at=day_at(jst_today() - timedelta(days=2), "11:00"),
            status=ReservationStatus.confirmed,
        )
    )
    db.flush()
    tickets.expire_overdue(db, customer_id=shop["customer"].id)
    usage = db.query(TicketUsage).filter(TicketUsage.customer_ticket_id == ticket.id).one()
    assert usage.used_count == 3 and usage.reason == "expired"
    assert ticket.remaining_count == 1
    assert usage.used_at == day_at(jst_today(), "00:00")


def test_close_day_requires_completion_then_locks(db, shop):
    today = jst_today()
    r = Reservation(
        store_id=shop["store"].id,
        customer_id=shop["customer"].id,
        staff_id=shop["staff"].id,
        customer_ticket_id=shop["ticket"].id,
        start_at=day_at(today, "10:00"),
        end_at=day_at(today, "11:00"),
    )
    db.add(r)
    db.flush()
    with pytest.raises(ServiceError) as err:
        closing.close_day(db, shop["store"], today, shop["staff"], complete_unfinished=False)
    assert err.value.code == "unfinished"
    closing.close_day(db, shop["store"], today, shop["staff"], complete_unfinished=True)
    assert r.status == ReservationStatus.completed
    assert shop["ticket"].remaining_count == 9
    with pytest.raises(ServiceError) as again:
        closing.close_day(db, shop["store"], today, shop["staff"], complete_unfinished=True)
    assert again.value.code == "already_closed"


def test_closed_day_refuses_changes(client, db, shop):
    today = jst_today()
    db.add(DailyClosing(store_id=shop["store"].id, business_date=today, closed_by=shop["admin"].id))
    db.flush()
    login(client, "staff@example.com")
    res = client.post(
        "/api/reservations",
        json={
            "store_id": str(shop["store"].id),
            "customer_id": str(shop["customer"].id),
            "staff_id": str(shop["staff"].id),
            "customer_ticket_id": str(shop["ticket"].id),
            "start_at": day_at(today, "20:00").isoformat(),
        },
    )
    assert res.json()["code"] == "day_closed"


def test_future_and_holiday_cannot_close(db, make, shop):
    with pytest.raises(ServiceError):
        closing.close_day(db, shop["store"], jst_today() + timedelta(days=1), shop["staff"], complete_unfinished=True)
    key = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[jst_today().weekday()]
    hours = dict(shop["store"].business_hours)
    hours[key] = None
    shop["store"].business_hours = hours
    db.flush()
    with pytest.raises(ServiceError) as err:
        closing.close_day(db, shop["store"], jst_today(), shop["staff"], complete_unfinished=True)
    assert err.value.code == "holiday"


def test_sales_report_three_parts_and_balance(db, make, shop):
    today = jst_today()
    t = shop["ticket"]  # 10 回 50,000 円
    tickets.consume(db, t, reason=UsageReason.visit, as_of=today)
    tickets.consume(db, t, reason=UsageReason.no_show, as_of=today)
    single = make.plan(shop["store"], total_count=1, price=8000, name="単発")
    expired = make.ticket(shop["customer"], single, expires_at=today - timedelta(days=2))
    tickets.expire_overdue(db, customer_id=shop["customer"].id)
    report = reports.sales_report(db, shop["store"].id, today - timedelta(days=6), today)
    assert report["no_show_revenue"] == 5000
    assert report["expired_revenue"] == 8000
    assert expired.status == TicketStatus.expired
    assert reports.deferred_balance(db, shop["store"].id) == 40000
