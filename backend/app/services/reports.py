"""売上レポート。テーブルを持たず visits / visit_items / ticket_usages を都度集計する。

売上合計 = 来店売上 + 無断キャンセル分 + 期限切れ失効分。
チケットの購入額 = 売上として計上した分 + 前受金残高 が常に一致する。
"""

import uuid
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.timezone import business_day_range, jst_date_sql
from app.models import (
    Customer,
    CustomerTicket,
    TicketStatus,
    TicketUsage,
    UsageReason,
    User,
    Visit,
    VisitItem,
)
from app.services import tickets

MAX_DAYS = 366


def _jst_day(column):
    return jst_date_sql(column)


def _period(db: Session, store_id: uuid.UUID, date_from: date, date_to: date) -> dict:
    start, _ = business_day_range(date_from)
    _, end = business_day_range(date_to)

    visit_rows = db.execute(
        select(_jst_day(Visit.visited_at), func.count(Visit.id), func.coalesce(func.sum(Visit.total_amount), 0))
        .where(Visit.store_id == store_id, Visit.visited_at >= start, Visit.visited_at < end)
        .group_by(_jst_day(Visit.visited_at))
    ).all()
    usage_rows = db.execute(
        select(_jst_day(TicketUsage.used_at), TicketUsage.reason, func.coalesce(func.sum(TicketUsage.amount), 0))
        .join(CustomerTicket, CustomerTicket.id == TicketUsage.customer_ticket_id)
        .join(Customer, Customer.id == CustomerTicket.customer_id)
        .where(
            Customer.store_id == store_id,
            TicketUsage.reason.in_((UsageReason.no_show, UsageReason.expired)),
            TicketUsage.used_at >= start,
            TicketUsage.used_at < end,
        )
        .group_by(_jst_day(TicketUsage.used_at), TicketUsage.reason)
    ).all()

    daily: dict[date, dict[str, int]] = defaultdict(lambda: {"visit": 0, "no_show": 0, "expired": 0})
    visit_count = 0
    for day, count, amount in visit_rows:
        daily[day]["visit"] += int(amount)
        visit_count += count
    for day, reason, amount in usage_rows:
        daily[day][reason] += int(amount)

    by_plan = db.execute(
        select(VisitItem.item_name_snapshot, func.count(VisitItem.id), func.sum(VisitItem.price_snapshot))
        .join(Visit, Visit.id == VisitItem.visit_id)
        .where(Visit.store_id == store_id, Visit.visited_at >= start, Visit.visited_at < end)
        .group_by(VisitItem.item_name_snapshot)
        .order_by(func.sum(VisitItem.price_snapshot).desc())
    ).all()
    by_staff_plan = db.execute(
        select(
            Visit.staff_id,
            User.name,
            VisitItem.item_name_snapshot,
            func.count(VisitItem.id),
            func.sum(VisitItem.price_snapshot),
        )
        .join(VisitItem, VisitItem.visit_id == Visit.id)
        .join(User, User.id == Visit.staff_id)
        .where(Visit.store_id == store_id, Visit.visited_at >= start, Visit.visited_at < end)
        .group_by(Visit.staff_id, User.name, VisitItem.item_name_snapshot)
    ).all()
    staff: dict[uuid.UUID, dict] = {}
    for staff_id, name, plan, count, amount in by_staff_plan:
        entry = staff.setdefault(staff_id, {"staff_id": staff_id, "name": name, "count": 0, "amount": 0, "plans": []})
        entry["count"] += count
        entry["amount"] += int(amount)
        entry["plans"].append({"name": plan, "count": count, "amount": int(amount)})
    for entry in staff.values():
        entry["plans"].sort(key=lambda p: -p["amount"])

    visit_total = sum(d["visit"] for d in daily.values())
    no_show_total = sum(d["no_show"] for d in daily.values())
    expired_total = sum(d["expired"] for d in daily.values())
    days = []
    cursor = date_from
    while cursor <= date_to:
        d = daily.get(cursor, {"visit": 0, "no_show": 0, "expired": 0})
        days.append({"date": cursor, **d, "total": d["visit"] + d["no_show"] + d["expired"]})
        cursor += timedelta(days=1)
    return {
        "from": date_from,
        "to": date_to,
        "total": visit_total + no_show_total + expired_total,
        "visit_sales": visit_total,
        "no_show_revenue": no_show_total,
        "expired_revenue": expired_total,
        "visit_count": visit_count,
        "by_plan": [{"name": n, "count": c, "amount": int(a)} for n, c, a in by_plan],
        "by_staff": sorted(staff.values(), key=lambda s: -s["amount"]),
        "daily": days,
    }


def _rate(current: int, previous: int) -> float | None:
    if previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


def deferred_balance(db: Session, store_id: uuid.UUID) -> int:
    rows = (
        db.execute(
            select(CustomerTicket)
            .join(Customer, Customer.id == CustomerTicket.customer_id)
            .where(Customer.store_id == store_id, CustomerTicket.status == TicketStatus.active)
        )
        .unique()
        .scalars()
        .all()
    )
    return sum(tickets.deferred_of(ticket) for ticket in rows)


def sales_report(db: Session, store_id: uuid.UUID, date_from: date, date_to: date) -> dict:
    tickets.expire_overdue(db, store_id=store_id)
    db.commit()
    length = (date_to - date_from).days + 1
    current = _period(db, store_id, date_from, date_to)
    prev_to = date_from - timedelta(days=1)
    previous = _period(db, store_id, prev_to - timedelta(days=length - 1), prev_to)
    return {
        **current,
        "previous": {
            k: previous[k]
            for k in ("from", "to", "total", "visit_sales", "no_show_revenue", "expired_revenue", "visit_count")
        },
        "change": {
            "total": _rate(current["total"], previous["total"]),
            "visit_sales": _rate(current["visit_sales"], previous["visit_sales"]),
            "visit_count": _rate(current["visit_count"], previous["visit_count"]),
        },
        "previous_by_plan": previous["by_plan"],
        "previous_by_staff": [
            {"staff_id": s["staff_id"], "name": s["name"], "amount": s["amount"], "count": s["count"]}
            for s in previous["by_staff"]
        ],
        "deferred_balance": deferred_balance(db, store_id),
    }
