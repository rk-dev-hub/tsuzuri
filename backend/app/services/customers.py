"""顧客一覧の集計・顧客の時系列。"""

import uuid
from typing import Any

from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.timezone import business_date_of, now_jst
from app.models import (
    Customer,
    CustomerAccount,
    CustomerNote,
    CustomerTicket,
    Reservation,
    ReservationStatus,
    TicketStatus,
    Visit,
)
from app.services import tickets
from app.services.booking_rules import reserved_counts

PAGE_SIZE = 30
KIND_LABELS = {"counseling": "カウンセリング", "session": "セッション記録", "condition": "体調・注意", "goal": "目標"}
STATUS_LABELS = {"confirmed": "予約", "completed": "来店済み", "cancelled": "キャンセル", "no_show": "無断キャンセル"}


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_customers(
    db: Session, store_id: uuid.UUID, *, q: str | None, sort: str, page: int, include_inactive: bool
) -> tuple[list[dict], int]:
    visit_stats = (
        select(Visit.customer_id, func.count(Visit.id).label("visits"), func.max(Visit.visited_at).label("last"))
        .group_by(Visit.customer_id)
        .subquery()
    )
    upcoming = (
        select(Reservation.customer_id, func.min(Reservation.start_at).label("next_at"))
        .where(Reservation.status == ReservationStatus.confirmed, Reservation.start_at >= now_jst())
        .group_by(Reservation.customer_id)
        .subquery()
    )
    remaining = (
        select(CustomerTicket.customer_id, func.sum(CustomerTicket.remaining_count).label("remaining"))
        .where(CustomerTicket.status == TicketStatus.active)
        .group_by(CustomerTicket.customer_id)
        .subquery()
    )
    reserved = (
        select(Reservation.customer_id, func.count(Reservation.id).label("reserved"))
        .where(Reservation.status == ReservationStatus.confirmed)
        .group_by(Reservation.customer_id)
        .subquery()
    )
    stmt: Select = (
        select(
            Customer,
            func.coalesce(visit_stats.c.visits, 0),
            visit_stats.c.last,
            upcoming.c.next_at,
            func.coalesce(remaining.c.remaining, 0) - func.coalesce(reserved.c.reserved, 0),
        )
        .outerjoin(visit_stats, visit_stats.c.customer_id == Customer.id)
        .outerjoin(upcoming, upcoming.c.customer_id == Customer.id)
        .outerjoin(remaining, remaining.c.customer_id == Customer.id)
        .outerjoin(reserved, reserved.c.customer_id == Customer.id)
        .where(Customer.store_id == store_id)
    )
    if not include_inactive:
        stmt = stmt.where(Customer.is_active.is_(True))
    if q and q.strip():
        like = f"%{_escape(q.strip())}%"
        digits = "".join(ch for ch in q if ch.isdigit())
        conditions: list[ColumnElement[bool]] = [
            Customer.name.ilike(like, escape="\\"),
            Customer.name_kana.ilike(like, escape="\\"),
            Customer.email.ilike(like, escape="\\"),
        ]
        if len(digits) >= 3:
            conditions.append(func.regexp_replace(Customer.phone, r"\D", "", "g").contains(digits))
        stmt = stmt.where(or_(*conditions))
    total = db.execute(select(func.count()).select_from(stmt.with_only_columns(Customer.id).subquery())).scalar_one()
    orders: dict[str, list[Any]] = {
        "name": [Customer.name_kana.asc().nulls_last(), Customer.name],
        "created": [Customer.created_at.desc()],
        "next": [upcoming.c.next_at.asc().nulls_last(), Customer.name],
    }
    order = orders.get(sort, [visit_stats.c.last.desc().nulls_last(), Customer.created_at.desc()])
    rows = db.execute(stmt.order_by(*order).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).unique().all()
    items: list[dict] = [
        {
            "id": c.id,
            "store_id": c.store_id,
            "name": c.name,
            "name_kana": c.name_kana,
            "phone": c.phone,
            "email": c.email,
            "rank": c.rank,
            "has_caution": bool(c.caution),
            "is_active": c.is_active,
            "visit_count": visits,
            "last_visit": business_date_of(last) if last else None,
            "next_reservation": next_at,
            "bookable_count": max(int(bookable or 0), 0),
            "created_at": c.created_at,
        }
        for c, visits, last, next_at, bookable in rows
    ]
    return items, total


def detail_stats(db: Session, customer: Customer) -> dict:
    visits, last = db.execute(
        select(func.count(Visit.id), func.max(Visit.visited_at)).where(Visit.customer_id == customer.id)
    ).one()
    next_at = db.execute(
        select(func.min(Reservation.start_at)).where(
            Reservation.customer_id == customer.id,
            Reservation.status == ReservationStatus.confirmed,
            Reservation.start_at >= now_jst(),
        )
    ).scalar()
    active = (
        db.execute(
            select(CustomerTicket).where(
                CustomerTicket.customer_id == customer.id, CustomerTicket.status == TicketStatus.active
            )
        )
        .unique()
        .scalars()
        .all()
    )
    account = db.get(CustomerAccount, customer.customer_account_id) if customer.customer_account_id else None
    return {
        "visit_count": visits,
        "last_visit": business_date_of(last) if last else None,
        "next_reservation": next_at,
        "deferred_total": sum(tickets.deferred_of(t) for t in active),
        "account_email": account.email if account else None,
    }


def ticket_rows(db: Session, customer: Customer) -> list[dict]:
    rows = (
        db.execute(
            select(CustomerTicket)
            .where(CustomerTicket.customer_id == customer.id)
            .order_by(
                (CustomerTicket.status == TicketStatus.active).desc(),
                CustomerTicket.expires_at.asc().nulls_last(),
                CustomerTicket.purchased_at.desc(),
            )
        )
        .unique()
        .scalars()
        .all()
    )
    reserved = reserved_counts(db, [t.id for t in rows])
    return [
        {
            "id": t.id,
            "ticket_plan_id": t.ticket_plan_id,
            "plan_name": t.plan.name,
            "duration_minutes": t.plan.duration_minutes,
            "total_count": t.total_count,
            "remaining_count": t.remaining_count,
            "reserved_count": reserved.get(t.id, 0),
            "bookable_count": max(t.remaining_count - reserved.get(t.id, 0), 0)
            if t.status == TicketStatus.active
            else 0,
            "price_paid": t.price_paid,
            "deferred_revenue": tickets.deferred_of(t),
            "purchased_at": t.purchased_at,
            "expires_at": t.expires_at,
            "status": t.status,
        }
        for t in rows
    ]


def timeline(db: Session, customer: Customer, limit: int = 100) -> list[dict]:
    events: list[dict] = []
    visits = (
        db.execute(select(Visit).where(Visit.customer_id == customer.id).order_by(Visit.visited_at.desc()).limit(limit))
        .unique()
        .scalars()
        .all()
    )
    for v in visits:
        events.append(
            {
                "kind": "visit",
                "at": v.visited_at,
                "title": "来店",
                "detail": "、".join(i.item_name_snapshot for i in v.items) or None,
                "staff_name": v.staff.name,
                "ref_id": v.reservation_id or v.id,
                "status": "completed",
            }
        )
    reservations = (
        db.execute(
            select(Reservation)
            .where(Reservation.customer_id == customer.id, Reservation.status != ReservationStatus.completed)
            .order_by(Reservation.start_at.desc())
            .limit(limit)
        )
        .unique()
        .scalars()
        .all()
    )
    for r in reservations:
        events.append(
            {
                "kind": "no_show" if r.status == ReservationStatus.no_show else "reservation",
                "at": r.start_at,
                "title": STATUS_LABELS.get(r.status, r.status),
                "detail": r.ticket.plan.name,
                "staff_name": r.staff.name,
                "ref_id": r.id,
                "status": r.status,
            }
        )
    notes = (
        db.execute(
            select(CustomerNote)
            .where(CustomerNote.customer_id == customer.id)
            .order_by(CustomerNote.created_at.desc())
            .limit(limit)
        )
        .unique()
        .scalars()
        .all()
    )
    for n in notes:
        events.append(
            {
                "kind": "note",
                "at": n.created_at,
                "title": KIND_LABELS.get(n.kind, "メモ"),
                "detail": n.content,
                "staff_name": n.author.name,
                "ref_id": n.id,
                "status": n.kind,
            }
        )
    purchases = (
        db.execute(
            select(CustomerTicket)
            .where(CustomerTicket.customer_id == customer.id)
            .order_by(CustomerTicket.purchased_at.desc())
            .limit(limit)
        )
        .unique()
        .scalars()
        .all()
    )
    for t in purchases:
        events.append(
            {
                "kind": "ticket",
                "at": t.purchased_at,
                "title": "チケット購入",
                "detail": f"{t.plan.name}（{t.total_count}回・{t.price_paid:,}円）",
                "staff_name": None,
                "ref_id": t.id,
                "status": t.status,
            }
        )
    events.sort(key=lambda e: e["at"], reverse=True)
    return events[:limit]
