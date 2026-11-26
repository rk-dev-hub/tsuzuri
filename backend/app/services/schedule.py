"""予約タイムラインの 1 日分の集計と、予約の表示用データ。"""

import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.timezone import business_day_range, day_window, jst_today
from app.models import Reservation, ReservationStatus, Store, User, Visit
from app.services.booking_rules import is_day_closed
from app.services.closing import is_regular_holiday


def first_visit_ids(db: Session, reservations: list[Reservation]) -> set[uuid.UUID]:
    """来店記録がまだない顧客の確定予約（初回）。"""
    customer_ids = {r.customer_id for r in reservations}
    if not customer_ids:
        return set()
    visited = set(db.execute(select(Visit.customer_id).where(Visit.customer_id.in_(customer_ids)).distinct()).scalars())
    return {r.id for r in reservations if r.customer_id not in visited}


def reservation_out(r: Reservation, first: bool = False) -> dict:
    return {
        "id": r.id,
        "store_id": r.store_id,
        "customer_id": r.customer_id,
        "customer_name": r.customer.name,
        "customer_kana": r.customer.name_kana,
        "customer_has_caution": bool(r.customer.caution),
        "staff_id": r.staff_id,
        "staff_name": r.staff.name,
        "staff_active": r.staff.is_active,
        "customer_ticket_id": r.customer_ticket_id,
        "plan_name": r.ticket.plan.name,
        "ticket_remaining": r.ticket.remaining_count,
        "ticket_total": r.ticket.total_count,
        "start_at": r.start_at,
        "end_at": r.end_at,
        "status": r.status,
        "source": r.source,
        "notes": r.notes,
        "is_first_visit": first,
    }


def reservations_of_day(db: Session, store_id: uuid.UUID, day: date) -> list[Reservation]:
    start, end = business_day_range(day)
    return list(
        db.execute(
            select(Reservation)
            .where(Reservation.store_id == store_id, Reservation.start_at >= start, Reservation.start_at < end)
            .order_by(Reservation.start_at)
        )
        .unique()
        .scalars()
    )


def day_summary(db: Session, store: Store, day: date) -> dict:
    reservations = reservations_of_day(db, store.id, day)
    active = [r for r in reservations if r.status in (ReservationStatus.confirmed, ReservationStatus.completed)]
    staff_rows = (
        db.execute(select(User).where(User.store_id == store.id).order_by(User.created_at)).unique().scalars().all()
    )
    staff_ids_with_booking = {r.staff_id for r in active}
    staff = []
    for member in staff_rows:
        if not member.is_active and member.id not in staff_ids_with_booking:
            continue
        window = day_window(member.weekly_shift, day)
        booked = sum(int((r.end_at - r.start_at).total_seconds() // 60) for r in active if r.staff_id == member.id)
        staff.append(
            {
                "id": member.id,
                "name": member.name,
                "is_active": member.is_active,
                "shift": {"start": window[0], "end": window[1]} if window else None,
                "off": window is None,
                "booked_minutes": booked,
                "available_minutes": int((window[1] - window[0]).total_seconds() // 60) if window else None,
            }
        )
    hours = day_window(store.business_hours, day)
    return {
        "date": day,
        "store_id": store.id,
        "store_hours": {"start": hours[0], "end": hours[1]} if hours else None,
        "holiday": is_regular_holiday(store, day),
        "closed": is_day_closed(db, store.id, day),
        "past": day < jst_today(),
        "reservation_count": len(active),
        "staff": staff,
    }


def count_of(db: Session, store_id: uuid.UUID, day: date, status: str) -> int:
    start, end = business_day_range(day)
    return db.execute(
        select(func.count(Reservation.id)).where(
            Reservation.store_id == store_id,
            Reservation.start_at >= start,
            Reservation.start_at < end,
            Reservation.status == status,
        )
    ).scalar_one()
