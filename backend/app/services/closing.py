"""日次締め（営業終了）。"""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.timezone import business_day_range, day_window, jst_date_sql, jst_today
from app.models import DailyClosing, Reservation, ReservationStatus, Store, User
from app.services import audit, tickets, visits
from app.services.errors import ServiceError


def unfinished(db: Session, store_id, day: date) -> list[Reservation]:
    start, end = business_day_range(day)
    stmt = (
        select(Reservation)
        .where(
            Reservation.store_id == store_id,
            Reservation.status == ReservationStatus.confirmed,
            Reservation.start_at >= start,
            Reservation.start_at < end,
        )
        .order_by(Reservation.start_at)
    )
    return list(db.execute(stmt).unique().scalars().all())


def is_regular_holiday(store: Store, day: date) -> bool:
    return bool(store.business_hours) and day_window(store.business_hours, day) is None


def close_day(db: Session, store: Store, day: date, actor: User, *, complete_unfinished: bool) -> DailyClosing:
    today = jst_today()
    if day > today:
        raise ServiceError("未来の日は営業終了にできません", 422, "future")
    if is_regular_holiday(store, day):
        raise ServiceError("定休日は営業終了の操作をしません", 422, "holiday")
    exists = db.execute(
        select(DailyClosing.id).where(DailyClosing.store_id == store.id, DailyClosing.business_date == day)
    ).first()
    if exists:
        raise ServiceError("この日はすでに営業を終了しています", 409, "already_closed")
    remaining = unfinished(db, store.id, day)
    if remaining and not complete_unfinished:
        raise ServiceError(f"完了していない予約が{len(remaining)}件あるため営業を終了できません", 409, "unfinished")
    for reservation in remaining:
        # 1 件でも完了できなければ例外で全体を取り消す（呼び出し側は commit しない）
        visits.visit_from_reservation(db, reservation, actor)
        reservation.status = ReservationStatus.completed
        audit.record(
            db,
            actor,
            "reservation.completed",
            "reservation",
            reservation.id,
            store_id=store.id,
            detail={"by": "closing"},
        )
    tickets.expire_overdue(db, store_id=store.id)
    closing = DailyClosing(store_id=store.id, business_date=day, closed_by=actor.id)
    db.add(closing)
    audit.record(
        db,
        actor,
        "closing.close",
        "daily_closing",
        f"{store.id}:{day}",
        store_id=store.id,
        detail={"date": day.isoformat(), "completed": len(remaining)},
    )
    db.commit()
    return closing


def status_range(db: Session, store: Store, date_from: date, date_to: date) -> list[dict]:
    """日ごとの状態（定休日・締め済み・未締め）と未完了・予約件数。"""
    closed = dict(
        db.execute(
            select(DailyClosing.business_date, DailyClosing.closed_at).where(
                DailyClosing.store_id == store.id,
                DailyClosing.business_date >= date_from,
                DailyClosing.business_date <= date_to,
            )
        ).all()
    )
    start, _ = business_day_range(date_from)
    _, end = business_day_range(date_to)
    day_expr = jst_date_sql(Reservation.start_at)
    rows = db.execute(
        select(day_expr, Reservation.status, func.count())
        .where(Reservation.store_id == store.id, Reservation.start_at >= start, Reservation.start_at < end)
        .group_by(day_expr, Reservation.status)
    ).all()
    counts: dict[date, dict[str, int]] = {}
    for day, status, count in rows:
        counts.setdefault(day, {})[status] = count
    today = jst_today()
    result = []
    day = date_from
    while day <= date_to:
        by_status = counts.get(day, {})
        if day in closed:
            state = "closed"
        elif is_regular_holiday(store, day):
            state = "holiday"
        elif day > today:
            state = "future"
        else:
            state = "open"
        result.append(
            {
                "date": day,
                "state": state,
                "closed_at": closed.get(day),
                "unfinished": by_status.get(ReservationStatus.confirmed, 0),
                "completed": by_status.get(ReservationStatus.completed, 0),
                "cancelled": by_status.get(ReservationStatus.cancelled, 0)
                + by_status.get(ReservationStatus.no_show, 0),
            }
        )
        day += timedelta(days=1)
    return result


def unclosed_past_days(db: Session, store: Store, lookback: int = 14) -> list[date]:
    """昨日以前で、予約があったのに締めていない営業日（締め忘れ）。"""
    today = jst_today()
    days = status_range(db, store, today - timedelta(days=lookback), today - timedelta(days=1))
    return [d["date"] for d in days if d["state"] == "open" and (d["unfinished"] or d["completed"])]
