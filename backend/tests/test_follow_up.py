from datetime import timedelta

from app.core.timezone import jst_today
from app.models import Reservation, ReservationStatus, Visit
from app.services import follow_up
from tests.conftest import day_at, login


def _visit(db, shop, customer, days_ago):
    day = jst_today() - timedelta(days=days_ago)
    db.add(
        Visit(
            store_id=shop["store"].id,
            customer_id=customer.id,
            staff_id=shop["staff"].id,
            visited_at=day_at(day, "10:00"),
        )
    )
    db.flush()


def _reasons(db, shop):
    return {f.name: f.reason for f in follow_up.find(db, shop["store"].id)}


def test_interval_overdue_uses_average(db, make, shop):
    c = make.customer(shop["store"], name="間隔あき")
    for ago in (60, 50, 40):  # 平均 10 日 → 21 日（下限）以上で対象
        _visit(db, shop, c, ago)
    assert _reasons(db, shop).get("間隔あき") == "interval_overdue"
    c2 = make.customer(shop["store"], name="まだ大丈夫")
    for ago in (40, 30, 20):
        _visit(db, shop, c2, ago)
    assert "まだ大丈夫" not in _reasons(db, shop)


def test_new_no_return_window(db, make, shop):
    for name, ago in (("6日前", 6), ("7日前", 7), ("30日前", 30), ("31日前", 31)):
        _visit(db, shop, make.customer(shop["store"], name=name), ago)
    reasons = _reasons(db, shop)
    assert "6日前" not in reasons and "31日前" not in reasons
    assert reasons["7日前"] == reasons["30日前"] == "new_no_return"


def test_ticket_expiring_and_next_reservation_excludes(db, make, shop):
    c = make.customer(shop["store"], name="期限近い")
    t = make.ticket(c, shop["plan"], expires_at=jst_today() + timedelta(days=20))
    assert _reasons(db, shop)["期限近い"] == "ticket_expiring"
    db.add(
        Reservation(
            store_id=shop["store"].id,
            customer_id=c.id,
            staff_id=shop["staff"].id,
            customer_ticket_id=t.id,
            start_at=day_at(jst_today() + timedelta(days=3), "10:00"),
            end_at=day_at(jst_today() + timedelta(days=3), "11:00"),
            status=ReservationStatus.confirmed,
        )
    )
    db.flush()
    assert "期限近い" not in _reasons(db, shop)


def test_dismiss_hides_for_30_days(client, db, make, shop):
    c = make.customer(shop["store"], name="対応済み")
    _visit(db, shop, c, 10)
    login(client, "staff@example.com")
    assert any(f["name"] == "対応済み" for f in client.get("/api/follow-ups").json())
    assert (
        client.post("/api/follow-ups/dismiss", json={"customer_id": str(c.id), "reason": "new_no_return"}).status_code
        == 204
    )
    assert not any(f["name"] == "対応済み" for f in client.get("/api/follow-ups").json())
