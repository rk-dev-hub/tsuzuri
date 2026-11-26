"""予約・来店・営業終了（締め）・売上レポート・ダッシュボード・フォロー。"""

import uuid
from dataclasses import asdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, ensure_store_access, store_for
from app.api.routes.customers import load_customer
from app.core.timezone import jst_today, now_jst
from app.db.session import get_db
from app.models import Reservation, ReservationSource, ReservationStatus, User
from app.schemas.staff import (
    CloseIn,
    DaySummaryOut,
    DismissIn,
    ReservationIn,
    ReservationOut,
    ReservationUpdate,
    VisitOut,
    WalkInIn,
)
from app.services import closing, follow_up, reports, reservations, schedule, visits
from app.services.errors import ServiceError, not_found
from app.services.reports import deferred_balance

router = APIRouter(tags=["operations"])
MAX_REPORT_DAYS = 366


# ---------------------------------------------------------------- 予約
def load_reservation(db: Session, user: User, reservation_id: uuid.UUID) -> Reservation:
    reservation = db.get(Reservation, reservation_id)
    if reservation is None:
        raise not_found("予約")
    ensure_store_access(user, reservation.store_id)
    return reservation


def _out(db: Session, reservation: Reservation) -> dict:
    first = schedule.first_visit_ids(db, [reservation]) if reservation.status == ReservationStatus.confirmed else set()
    return schedule.reservation_out(reservation, reservation.id in first)


@router.get("/reservations", response_model=list[ReservationOut])
def list_reservations(
    store_id: uuid.UUID | None = None,
    target_date: date | None = Query(default=None, alias="date"),
    customer_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict]:
    if customer_id is not None:
        customer = load_customer(db, user, customer_id)
        rows = list(
            db.execute(
                select(Reservation)
                .where(Reservation.customer_id == customer.id)
                .order_by(Reservation.start_at.desc())
                .limit(200)
            )
            .unique()
            .scalars()
        )
    else:
        store = store_for(db, user, store_id)
        rows = schedule.reservations_of_day(db, store.id, target_date or jst_today())
    first = schedule.first_visit_ids(db, [r for r in rows if r.status == ReservationStatus.confirmed])
    return [schedule.reservation_out(r, r.id in first) for r in rows]


@router.get("/reservations/day-summary", response_model=DaySummaryOut)
def day_summary(
    store_id: uuid.UUID | None = None,
    target_date: date | None = Query(default=None, alias="date"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    return schedule.day_summary(db, store_for(db, user, store_id), target_date or jst_today())


@router.post("/reservations", response_model=ReservationOut, status_code=status.HTTP_201_CREATED)
def create_reservation(
    payload: ReservationIn, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> dict:
    store = store_for(db, user, payload.store_id)
    reservation = reservations.create(
        db,
        store=store,
        customer_id=payload.customer_id,
        staff_id=payload.staff_id,
        customer_ticket_id=payload.customer_ticket_id,
        start_at=payload.start_at,
        source=ReservationSource(payload.source),
        notes=(payload.notes or "").strip() or None,
        actor=user,
    )
    return _out(db, reservation)


@router.get("/reservations/{reservation_id}", response_model=ReservationOut)
def get_reservation(
    reservation_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> dict:
    return _out(db, load_reservation(db, user, reservation_id))


@router.patch("/reservations/{reservation_id}", response_model=ReservationOut)
def update_reservation(
    reservation_id: uuid.UUID,
    payload: ReservationUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    reservation = load_reservation(db, user, reservation_id)
    changes = payload.model_dump(exclude_unset=True)
    for key in ("start_at", "end_at", "staff_id", "customer_ticket_id", "status"):
        if key in changes and changes[key] is None:
            changes.pop(key)
    if "notes" in changes:
        changes["notes"] = (changes["notes"] or "").strip() or None
    return _out(db, reservations.update(db, reservation, changes, user))


@router.post("/reservations/{reservation_id}/restore", response_model=ReservationOut)
def restore_reservation(
    reservation_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> dict:
    return _out(db, reservations.restore(db, load_reservation(db, user, reservation_id), user))


# ---------------------------------------------------------------- 来店（予約なし）
@router.post("/visits", response_model=VisitOut, status_code=status.HTTP_201_CREATED)
def walk_in(payload: WalkInIn, db: Session = Depends(get_db), user: User = Depends(current_user)) -> VisitOut:
    store = store_for(db, user, payload.store_id)
    customer = load_customer(db, user, payload.customer_id)
    staff = db.get(User, payload.staff_id)
    if customer.store_id != store.id:
        raise not_found("顧客")
    if staff is None or staff.store_id != store.id:
        raise not_found("担当スタッフ")
    visit = visits.create_walk_in(
        db,
        store=store,
        customer=customer,
        staff=staff,
        plan_id=payload.ticket_plan_id,
        notes=(payload.notes or "").strip() or None,
        actor=user,
    )
    db.commit()
    return VisitOut(id=visit.id, total_amount=visit.total_amount, visited_at=visit.visited_at)


# ---------------------------------------------------------------- 営業終了
@router.get("/closings")
def list_closings(
    store_id: uuid.UUID | None = None,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict]:
    store = store_for(db, user, store_id)
    today = jst_today()
    date_to = date_to or today
    date_from = date_from or date_to - timedelta(days=13)
    if date_to < date_from or (date_to - date_from).days > 62:
        raise ServiceError("期間は 63 日以内で指定してください")
    return closing.status_range(db, store, date_from, date_to)


@router.post("/closings", status_code=status.HTTP_201_CREATED)
def close(payload: CloseIn, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    store = store_for(db, user, payload.store_id)
    row = closing.close_day(db, store, payload.business_date, user, complete_unfinished=payload.complete_unfinished)
    return {"business_date": row.business_date, "closed_at": row.closed_at}


@router.get("/closings/unfinished", response_model=list[ReservationOut])
def unfinished(
    store_id: uuid.UUID | None = None,
    target_date: date = Query(alias="date"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict]:
    store = store_for(db, user, store_id)
    return [schedule.reservation_out(r) for r in closing.unfinished(db, store.id, target_date)]


# ---------------------------------------------------------------- 売上レポート
def _check_period(date_from: date, date_to: date) -> None:
    if date_to < date_from:
        raise ServiceError("終了日は開始日以降にしてください")
    if (date_to - date_from).days >= MAX_REPORT_DAYS:
        raise ServiceError("期間は 1 年以内で指定してください")


@router.get("/reports/sales")
def sales(
    store_id: uuid.UUID | None = None,
    date_from: date = Query(alias="from"),
    date_to: date = Query(alias="to"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    store = store_for(db, user, store_id)
    _check_period(date_from, date_to)
    return reports.sales_report(db, store.id, date_from, date_to)


# ---------------------------------------------------------------- ダッシュボード・フォロー
def _follow_out(item: follow_up.FollowUp) -> dict:
    data = asdict(item)
    data["label"] = item.label
    data.pop("priority", None)
    return data


@router.get("/dashboard")
def dashboard(
    store_id: uuid.UUID | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> dict:
    store = store_for(db, user, store_id)
    today = jst_today()
    todays = schedule.reservations_of_day(db, store.id, today)
    first = schedule.first_visit_ids(db, [r for r in todays if r.status == ReservationStatus.confirmed])
    month_start = today.replace(day=1)
    report = reports.sales_report(db, store.id, month_start, today)
    follow_ups = follow_up.find(db, store.id, today)
    now = now_jst()

    return {
        "date": today,
        "store": {"id": store.id, "name": store.name},
        "kpi": {
            "today_reservations": sum(1 for r in todays if r.status != ReservationStatus.cancelled),
            "today_remaining": sum(1 for r in todays if r.status == ReservationStatus.confirmed and r.end_at > now),
            "today_first_visits": len(first),
            "month_sales": report["total"],
            "month_change": report["change"]["total"],
            "month_visits": report["visit_count"],
            "deferred_balance": deferred_balance(db, store.id),
            "follow_up_count": len(follow_ups),
        },
        "today": [
            schedule.reservation_out(r, r.id in first) for r in todays if r.status != ReservationStatus.cancelled
        ],
        "follow_ups": [_follow_out(f) for f in follow_ups[:5]],
        "unclosed_days": closing.unclosed_past_days(db, store),
    }


@router.get("/follow-ups")
def list_follow_ups(
    store_id: uuid.UUID | None = None,
    reason: str | None = Query(default=None, max_length=30),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict]:
    store = store_for(db, user, store_id)
    items = follow_up.find(db, store.id)
    if reason:
        items = [i for i in items if i.reason == reason or any(r.get("reason") == reason for r in i.reasons)]
    return [_follow_out(i) for i in items]


@router.post("/follow-ups/dismiss", status_code=status.HTTP_204_NO_CONTENT)
def dismiss(payload: DismissIn, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    follow_up.dismiss(db, load_customer(db, user, payload.customer_id), payload.reason, user)
