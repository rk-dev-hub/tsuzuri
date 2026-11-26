"""別々の接続から同時に同じ枠を予約しても、DB の排他制約で片方だけが通る。"""

from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.timezone import jst_today
from app.models import NO_OVERLAP_CONSTRAINT, Customer, CustomerTicket, Reservation, Store, TicketPlan, User
from tests.conftest import OPEN_ALL_WEEK, day_at, engine


@pytest.fixture
def committed():
    with Session(engine) as s:
        store = Store(name="同時予約テスト", business_hours=OPEN_ALL_WEEK)
        s.add(store)
        s.flush()
        staff = User(email="race@example.com", name="担当", role="staff", store_id=store.id, password_hash="x")
        customer = Customer(store_id=store.id, name="顧客")
        plan = TicketPlan(store_id=store.id, name="券", total_count=5, price=5000, duration_minutes=60)
        s.add_all([staff, customer, plan])
        s.flush()
        ticket = CustomerTicket(
            customer_id=customer.id, ticket_plan_id=plan.id, total_count=5, remaining_count=5, price_paid=5000
        )
        s.add(ticket)
        s.commit()
        ids = {"store": store.id, "staff": staff.id, "customer": customer.id, "ticket": ticket.id}
    yield ids
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM reservations WHERE store_id = :s"), {"s": ids["store"]})
        conn.execute(text("DELETE FROM customer_tickets WHERE id = :t"), {"t": ids["ticket"]})
        conn.execute(text("DELETE FROM ticket_plans WHERE store_id = :s"), {"s": ids["store"]})
        conn.execute(text("DELETE FROM customers WHERE store_id = :s"), {"s": ids["store"]})
        conn.execute(text("DELETE FROM users WHERE store_id = :s"), {"s": ids["store"]})
        conn.execute(text("DELETE FROM stores WHERE id = :s"), {"s": ids["store"]})


def _reservation(ids, start):
    return Reservation(
        store_id=ids["store"],
        customer_id=ids["customer"],
        staff_id=ids["staff"],
        customer_ticket_id=ids["ticket"],
        start_at=start,
        end_at=start + timedelta(hours=1),
    )


def test_exclusion_constraint_blocks_parallel_overlap(committed):
    start = day_at(jst_today() + timedelta(days=1), "10:00")
    first, second = Session(engine), Session(engine)
    try:
        first.add(_reservation(committed, start))
        second.add(_reservation(committed, start + timedelta(minutes=30)))
        first.commit()
        with pytest.raises(IntegrityError) as err:
            second.commit()
        assert NO_OVERLAP_CONSTRAINT in str(err.value.orig)
    finally:
        first.close()
        second.close()


def test_cancelled_reservations_do_not_block(committed):
    start = day_at(jst_today() + timedelta(days=1), "13:00")
    with Session(engine) as s:
        cancelled = _reservation(committed, start)
        cancelled.status = "cancelled"
        s.add_all([cancelled, _reservation(committed, start)])
        s.commit()
