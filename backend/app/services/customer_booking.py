"""顧客向け予約アプリからの予約作成・キャンセルと、顧客レコードの紐付け。

予約できるかどうかの判定は services/booking_rules.py（店舗スタッフ用APIと共通）に任せ、
ここでは顧客固有の手順（顧客レコードの解決・チケットの選択・担当の割り当て・同時予約時の再試行）を扱う。

顧客には予約できない理由を区別させない（休日・埋まり・時間外をすべて同じ文言にする）。
違反の内容はサーバーのログにだけ出す。
"""

import logging
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.timezone import business_date_of, business_day_range
from app.models import (
    NO_CUSTOMER_OVERLAP_CONSTRAINT,
    NO_OVERLAP_CONSTRAINT,
    Customer,
    CustomerAccount,
    CustomerTicket,
    Reservation,
    ReservationSource,
    ReservationStatus,
    Store,
    TicketPlan,
    User,
)
from app.schemas.hours import booking_settings_of
from app.services import availability, booking_rules
from app.services import notification as customer_notification
from app.services.booking_rules import is_day_closed as is_closed
from app.services.customer_link import my_customer_for_store
from app.services.errors import ServiceError
from app.services.tickets import pick_fefo

logger = logging.getLogger(__name__)

SLOT_UNAVAILABLE = "この時間は予約できません。別の日時をお選びください"
TICKET_UNAVAILABLE = "このチケットでは予約できません。店舗にお問い合わせください"
CANCEL_DEADLINE_PASSED = "キャンセル期限を過ぎているため、お手数ですが店舗へお電話ください"
CANCEL_UNAVAILABLE = "この予約はキャンセルできません。お手数ですが店舗へお電話ください"
RESERVATION_NOT_FOUND = "予約が見つかりません"
PROFILE_REQUIRED = "お名前と電話番号を登録してから予約してください"

STORE_NOT_AVAILABLE = "この店舗ではご予約いただけません"


def _slot_error(violations: list[booking_rules.BookingViolation]) -> ServiceError:
    """理由はログにだけ残し、顧客には共通の文言を返す。"""
    logger.info("顧客の予約を拒否しました: %s", [violation.code for violation in violations])
    return ServiceError(SLOT_UNAVAILABLE, status_code=409)


def pick_ticket(db: Session, customer: Customer, plan: TicketPlan, target_date: date) -> CustomerTicket | None:
    """予約に使えるチケットを 1 枚選ぶ（期限の近い順、予約に使える回数が残っているもの）。行ロックを取る。"""
    return pick_fefo(db, customer, plan.id, target_date, need_bookable=True)


def _confirmed_counts(db: Session, staff_ids: list[uuid.UUID], business_date: date) -> dict[uuid.UUID, int]:
    if not staff_ids:
        return {}
    day_start, day_end = business_day_range(business_date)
    stmt = (
        select(Reservation.staff_id, func.count(Reservation.id))
        .where(
            Reservation.staff_id.in_(staff_ids),
            Reservation.status == ReservationStatus.confirmed,
            Reservation.start_at >= day_start,
            Reservation.start_at < day_end,
        )
        .group_by(Reservation.staff_id)
    )
    return {staff_id: count for staff_id, count in db.execute(stmt).all()}


def assignable_staff(
    db: Session,
    *,
    store: Store,
    start_at: datetime,
    end_at: datetime,
    now: datetime,
    customer: Customer,
    ticket: CustomerTicket,
) -> list[User]:
    """指名なしのときの担当候補。その日の確定予約が少ない順、同数ならスタッフ名の昇順（決定的にする）。"""
    free = [
        staff
        for staff in availability.candidate_staff(db, store)
        if not booking_rules.find_violations(
            db,
            store=store,
            staff=staff,
            start_at=start_at,
            end_at=end_at,
            mode="customer",
            now=now,
            customer=customer,
            ticket=ticket,
        )
    ]
    counts = _confirmed_counts(db, [staff.id for staff in free], business_date_of(start_at))
    return sorted(free, key=lambda staff: (counts.get(staff.id, 0), staff.name))


def create_reservation(
    db: Session,
    *,
    account: CustomerAccount,
    store: Store,
    plan: TicketPlan,
    staff: User | None,
    start_at: datetime,
    now: datetime,
    notes: str | None = None,
) -> Reservation:
    """顧客の予約を1トランザクションで作る。

    手順: 紐付け済みの顧客レコードの確認 → チケットのロックと検証 → 予約ルールの再検証 → 担当の決定 → INSERT。
    事前チェックの直後に他の予約が入った場合はDBの排他制約で弾かれる。指名なしのときだけ、
    別のスタッフで1回だけやり直す。
    """
    if not (account.name and account.phone):
        raise ServiceError(PROFILE_REQUIRED, status_code=422)

    end_at = start_at + timedelta(minutes=plan.duration_minutes)

    for attempt in range(2):
        # 顧客として登録済みの店舗でだけ予約できる（顧客レコードは店舗が作る。予約時には作らない）
        customer = my_customer_for_store(db, account, store.id)
        if customer is None:
            raise ServiceError(STORE_NOT_AVAILABLE, status_code=404)

        # 予約は必ずチケットを使う（単発 = 1 回のチケット、回数券 = 複数回のチケット）
        ticket = pick_ticket(db, customer, plan, business_date_of(start_at))
        if ticket is None:
            raise ServiceError(TICKET_UNAVAILABLE, status_code=409)

        if staff is not None:
            violations = booking_rules.find_violations(
                db,
                store=store,
                staff=staff,
                start_at=start_at,
                end_at=end_at,
                mode="customer",
                now=now,
                customer=customer,
                ticket=ticket,
            )
            if violations:
                raise _slot_error(violations)
            assigned = staff
        else:
            candidates = assignable_staff(
                db, store=store, start_at=start_at, end_at=end_at, now=now, customer=customer, ticket=ticket
            )
            if not candidates:
                raise _slot_error(
                    [booking_rules.BookingViolation("no_staff_available", "空いているスタッフがいません")]
                )
            assigned = candidates[0]

        reservation = Reservation(
            store_id=store.id,
            customer_id=customer.id,
            customer_account_id=account.id,
            staff_id=assigned.id,
            customer_ticket_id=ticket.id,
            start_at=start_at,
            end_at=end_at,
            status=ReservationStatus.confirmed,
            source=ReservationSource.web,
            notes=notes,
        )
        db.add(reservation)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if NO_CUSTOMER_OVERLAP_CONSTRAINT in str(exc.orig):
                # 同じお客様の別の予約と同時に確定しようとした（別タブからの連打など）。やり直しても同じ
                logger.info("同じ顧客の予約が同じ時間に重なりました: store=%s start=%s", store.id, start_at)
                raise ServiceError(SLOT_UNAVAILABLE, status_code=409) from exc
            if NO_OVERLAP_CONSTRAINT not in str(exc.orig):
                raise
            if staff is not None or attempt == 1:
                logger.info("同時予約により予約できませんでした: store=%s start=%s", store.id, start_at)
                raise ServiceError(SLOT_UNAVAILABLE, status_code=409) from exc
            continue  # 指名なしなら別のスタッフで1回だけやり直す

        db.refresh(reservation)
        customer_notification.send_reservation_confirmed(
            db, account.email, store, reservation, ticket_label(plan), assigned.name
        )
        return reservation

    raise ServiceError(SLOT_UNAVAILABLE, status_code=409)


def ticket_label(plan: TicketPlan | None) -> str:
    """メールなどに出す予約の内容（チケット名）。"""
    return plan.name if plan is not None else ""


def own_reservation(db: Session, account: CustomerAccount, reservation_id: uuid.UUID) -> Reservation:
    """自分の予約だけを取り出す。他人の予約・存在しない予約はどちらも同じ 404 にする。"""
    reservation = db.get(Reservation, reservation_id)
    if reservation is None:
        raise ServiceError(RESERVATION_NOT_FOUND, status_code=404)
    if reservation.customer_account_id != account.id:
        customer = db.get(Customer, reservation.customer_id)
        if customer is None or customer.customer_account_id != account.id:
            raise ServiceError(RESERVATION_NOT_FOUND, status_code=404)
    return reservation


def cancel_deadline(reservation: Reservation, store: Store) -> datetime:
    settings = booking_settings_of(store.booking_settings)
    return reservation.start_at - timedelta(hours=settings.cancel_deadline_hours)


def can_cancel(db: Session, reservation: Reservation, store: Store, now: datetime) -> bool:
    if reservation.status != ReservationStatus.confirmed:
        return False
    if now > cancel_deadline(reservation, store):
        return False
    return not is_closed(db, store.id, business_date_of(reservation.start_at))


def cancel_reservation(
    db: Session, *, account: CustomerAccount, reservation_id: uuid.UUID, now: datetime
) -> Reservation:
    reservation = own_reservation(db, account, reservation_id)
    store = db.get(Store, reservation.store_id)
    if store is None:
        raise ServiceError(RESERVATION_NOT_FOUND, status_code=404)

    if reservation.status != ReservationStatus.confirmed:
        raise ServiceError(CANCEL_UNAVAILABLE, status_code=409)
    if is_closed(db, store.id, business_date_of(reservation.start_at)):
        raise ServiceError(CANCEL_UNAVAILABLE, status_code=409)
    if now > cancel_deadline(reservation, store):
        raise ServiceError(CANCEL_DEADLINE_PASSED, status_code=409)

    reservation.status = ReservationStatus.cancelled
    db.commit()
    db.refresh(reservation)

    plan = None
    if reservation.customer_ticket_id:
        ticket = db.get(CustomerTicket, reservation.customer_ticket_id)
        plan = db.get(TicketPlan, ticket.ticket_plan_id) if ticket else None
    staff = db.get(User, reservation.staff_id) if reservation.staff_id else None
    customer_notification.send_reservation_cancelled(
        db, account.email, store, reservation, ticket_label(plan), staff.name if staff else None
    )
    return reservation
