"""店舗スタッフによる予約の作成・変更・ステータス操作。"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.timezone import business_date_of, now_jst
from app.models import (
    NO_CUSTOMER_OVERLAP_CONSTRAINT,
    NO_OVERLAP_CONSTRAINT,
    Customer,
    CustomerTicket,
    Reservation,
    ReservationSource,
    ReservationStatus,
    Store,
    User,
)
from app.services import audit, booking_rules, visits
from app.services.errors import ServiceError, not_found

TERMINAL = (ReservationStatus.completed, ReservationStatus.cancelled, ReservationStatus.no_show)


def _raise_first(violations: list[booking_rules.BookingViolation]) -> None:
    if violations:
        first = violations[0]
        raise ServiceError(first.message, first.status_code, first.code)


def commit_or_conflict(db: Session) -> None:
    """排他制約（同時予約）違反を 409 に変換して commit する。"""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if NO_OVERLAP_CONSTRAINT in str(exc.orig):
            raise ServiceError("同じスタッフの別の予約と時間が重なっています", 409, "overlap") from exc
        if NO_CUSTOMER_OVERLAP_CONSTRAINT in str(exc.orig):
            raise ServiceError("このお客様は同じ時間に別の予約があります", 409, "customer_overlap") from exc
        raise


def _load_targets(db: Session, store: Store, customer_id, staff_id, ticket_id):
    customer = db.get(Customer, customer_id)
    if customer is None or customer.store_id != store.id:
        raise not_found("顧客")
    staff = db.get(User, staff_id)
    if staff is None or staff.store_id != store.id:
        raise not_found("担当スタッフ")
    ticket = db.get(CustomerTicket, ticket_id, with_for_update=True) if ticket_id else None
    if ticket_id and (ticket is None or ticket.customer_id != customer.id):
        raise not_found("チケット")
    return customer, staff, ticket


def create(
    db: Session,
    *,
    store: Store,
    customer_id: uuid.UUID,
    staff_id: uuid.UUID,
    customer_ticket_id: uuid.UUID,
    start_at: datetime,
    source: ReservationSource,
    notes: str | None,
    actor: User,
    now: datetime | None = None,
) -> Reservation:
    now = now or now_jst()
    customer, staff, ticket = _load_targets(db, store, customer_id, staff_id, customer_ticket_id)
    end_at = start_at + timedelta(minutes=ticket.plan.duration_minutes)
    _raise_first(
        booking_rules.find_violations(
            db,
            mode="staff",
            store=store,
            staff=staff,
            start_at=start_at,
            end_at=end_at,
            now=now,
            customer=customer,
            ticket=ticket,
        )
    )
    reservation = Reservation(
        store_id=store.id,
        customer_id=customer.id,
        staff_id=staff.id,
        customer_ticket_id=ticket.id,
        start_at=start_at,
        end_at=end_at,
        status=ReservationStatus.confirmed,
        source=source if source != ReservationSource.web else ReservationSource.manual,
        notes=notes,
        created_by=actor.id,
    )
    db.add(reservation)
    commit_or_conflict(db)
    db.refresh(reservation)
    return reservation


def update(
    db: Session,
    reservation: Reservation,
    changes: dict,
    actor: User,
    now: datetime | None = None,
) -> Reservation:
    """時間・担当・チケット・メモの変更と、ステータスの変更（同時には 1 種類ずつ扱う）。"""
    now = now or now_jst()
    store = db.get(Store, reservation.store_id)
    if store is None:  # 外部キーがあるので通常は起きない
        raise ServiceError("店舗が見つかりません", 404)
    new_status = changes.pop("status", None)
    notes_only = set(changes) <= {"notes"}

    if reservation.status in TERMINAL and not notes_only:
        raise ServiceError("完了・キャンセル・無断キャンセルの予約は変更できません", 422, "terminal")
    if new_status is not None and new_status != reservation.status and changes.keys() - {"notes"}:
        raise ServiceError("ステータスと時間・担当は別々に変更してください")

    if "notes" in changes:
        reservation.notes = changes.pop("notes")

    if changes:
        start_at = changes.get("start_at", reservation.start_at)
        staff_id = changes.get("staff_id", reservation.staff_id)
        ticket_id = changes.get("customer_ticket_id", reservation.customer_ticket_id)
        customer, staff, ticket = _load_targets(db, store, reservation.customer_id, staff_id, ticket_id)
        if "end_at" in changes:
            end_at = changes["end_at"]
        elif "start_at" in changes or "customer_ticket_id" in changes:
            end_at = start_at + (
                reservation.end_at - reservation.start_at
                if "customer_ticket_id" not in changes
                else timedelta(minutes=ticket.plan.duration_minutes)
            )
        else:
            end_at = reservation.end_at
        if end_at <= start_at:
            raise ServiceError("終了時刻は開始時刻より後にしてください")
        if (end_at - start_at) > timedelta(hours=8):
            raise ServiceError("予約は 8 時間以内にしてください")
        # 動かす前の日が締め済みなら、別の日へ移すこともできない
        violation = booking_rules.check_day_closed(db, store, reservation.start_at)
        if violation:
            _raise_first([violation])
        if business_date_of(reservation.start_at) != business_date_of(start_at):
            past = booking_rules.check_not_past_date(reservation.start_at, now)
            if past:
                raise ServiceError("過去の予約は別の日に移せません", 422, "past_date")
        time_changed = (
            start_at != reservation.start_at or end_at != reservation.end_at or staff_id != reservation.staff_id
        )
        _raise_first(
            booking_rules.find_violations(
                db,
                mode="staff",
                store=store,
                staff=staff,
                start_at=start_at,
                end_at=end_at,
                now=now,
                customer=customer,
                ticket=ticket if ticket_id != reservation.customer_ticket_id else None,
                exclude_reservation_id=reservation.id,
                check_time=time_changed,
            )
        )
        reservation.start_at, reservation.end_at = start_at, end_at
        reservation.staff_id, reservation.customer_ticket_id = staff_id, ticket_id

    if new_status is not None and new_status != reservation.status:
        _change_status(db, store, reservation, ReservationStatus(new_status), actor, now)

    commit_or_conflict(db)
    db.refresh(reservation)
    return reservation


def _change_status(
    db: Session, store: Store, reservation: Reservation, new_status: ReservationStatus, actor: User, now: datetime
) -> None:
    if reservation.status != ReservationStatus.confirmed:
        raise ServiceError("確定中の予約だけステータスを変更できます", 422, "terminal")
    if booking_rules.is_day_closed(db, store.id, business_date_of(reservation.start_at)):
        raise ServiceError("この日はすでに営業を終了しているため変更できません", 422, "day_closed")
    if new_status in (ReservationStatus.completed, ReservationStatus.no_show) and (
        business_date_of(reservation.start_at) > business_date_of(now)
    ):
        label = "完了" if new_status == ReservationStatus.completed else "無断キャンセル"
        raise ServiceError(f"未来の予約は{label}にできません（キャンセルのみ可能です）", 422, "future")
    if new_status == ReservationStatus.completed:
        visits.visit_from_reservation(db, reservation, actor)
    elif new_status == ReservationStatus.no_show:
        visits.record_no_show(db, reservation)
    elif new_status != ReservationStatus.cancelled:
        raise ServiceError("このステータスには変更できません")
    previous = reservation.status
    reservation.status = new_status
    audit.record(
        db,
        actor,
        f"reservation.{new_status}",
        "reservation",
        reservation.id,
        store_id=store.id,
        detail={"from": previous, "start_at": reservation.start_at.isoformat()},
    )


def restore(db: Session, reservation: Reservation, actor: User) -> Reservation:
    """誤って完了にした予約を確定へ戻す（管理者のみ・締め前のみ）。来店記録と消化も取り消す。"""
    if not actor.is_admin:
        raise ServiceError("完了の取り消しは管理者だけができます", 403, "forbidden")
    if reservation.status != ReservationStatus.completed:
        raise ServiceError("完了した予約だけ確定に戻せます")
    if booking_rules.is_day_closed(db, reservation.store_id, business_date_of(reservation.start_at)):
        raise ServiceError("この日はすでに営業を終了しているため戻せません", 422, "day_closed")
    visits.revert_reservation_visit(db, reservation)
    reservation.status = ReservationStatus.confirmed
    audit.record(db, actor, "reservation.restore", "reservation", reservation.id, store_id=reservation.store_id)
    commit_or_conflict(db)
    db.refresh(reservation)
    return reservation
