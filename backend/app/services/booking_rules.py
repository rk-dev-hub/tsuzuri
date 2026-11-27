"""予約できるかどうかの判定を 1 か所に集める。

スタッフ用 API（電話予約などの代理入力）と顧客向け API は必ずここの関数を使う。
判定を 2 か所に書くと、画面に出した空き枠と実際に予約できる枠がずれるため。
メッセージはスタッフ向け。顧客には理由を区別しない共通文言に変換する。
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.timezone import JST, business_date_of, day_window, weekday_key
from app.models import (
    Customer,
    CustomerTicket,
    DailyClosing,
    Reservation,
    ReservationStatus,
    Store,
    TicketStatus,
    User,
)
from app.schemas.hours import booking_settings_of

# 枠を占有するステータス。完了は実際に施術した時間なので占有したまま、キャンセル・無断は枠を空ける
ACTIVE_STATUSES = (ReservationStatus.confirmed, ReservationStatus.completed)

Mode = Literal["staff", "customer"]


@dataclass(frozen=True)
class BookingViolation:
    code: str
    message: str
    status_code: int = 422


def is_day_closed(db: Session, store_id: uuid.UUID, day) -> bool:
    stmt = select(DailyClosing.id).where(DailyClosing.store_id == store_id, DailyClosing.business_date == day)
    return db.execute(stmt).first() is not None


def check_not_past_date(start_at: datetime, now: datetime) -> BookingViolation | None:
    """過去の日付には入れられない。今日なら開始時刻を過ぎていてもよい（飛び込み・「今から行けます」）。"""
    if business_date_of(start_at) < business_date_of(now):
        return BookingViolation("past_date", "過去の日付には予約を入れられません")
    return None


def check_same_day(start_at: datetime, end_at: datetime) -> BookingViolation | None:
    end_day = business_date_of(end_at - timedelta(microseconds=1))
    if business_date_of(start_at) != end_day:
        return BookingViolation("cross_midnight", "日をまたぐ予約は入れられません")
    return None


def check_store_closed_day(store: Store, start_at: datetime) -> BookingViolation | None:
    """定休日。営業時間が未設定の店舗は制限しない。"""
    if not store.business_hours:
        return None
    if day_window(store.business_hours, business_date_of(start_at)) is None:
        return BookingViolation("store_closed_day", "この曜日は定休日のため予約できません")
    return None


def check_day_closed(db: Session, store: Store, start_at: datetime) -> BookingViolation | None:
    if is_day_closed(db, store.id, business_date_of(start_at)):
        return BookingViolation("day_closed", "この日はすでに営業を終了しているため変更できません")
    return None


def check_business_hours(store: Store, start_at: datetime, end_at: datetime) -> BookingViolation | None:
    """営業時間の時刻範囲。顧客向けのみ（スタッフは営業時間外の代理入力をすることがあるため）。"""
    day = business_date_of(start_at)
    window = day_window(store.business_hours, day)
    if window is None:
        return None
    if start_at.astimezone(JST) < window[0] or end_at.astimezone(JST) > window[1]:
        return BookingViolation("outside_business_hours", "店舗の営業時間外です")
    return None


def check_staff(staff: User, store: Store) -> BookingViolation | None:
    if staff.store_id != store.id:
        return BookingViolation("staff_other_store", "この店舗のスタッフではありません", 404)
    if not staff.is_active:
        return BookingViolation("staff_inactive", "無効化されたスタッフは担当にできません")
    return None


def check_staff_shift(staff: User, start_at: datetime, end_at: datetime) -> BookingViolation | None:
    """曜日固定の勤務パターン。未設定のスタッフは制限しない。"""
    if not staff.weekly_shift:
        return None
    day = business_date_of(start_at)
    window = day_window(staff.weekly_shift, day)
    if window is None:
        return BookingViolation("staff_day_off", f"{staff.name}さんはこの曜日がお休みです")
    if start_at.astimezone(JST) < window[0] or end_at.astimezone(JST) > window[1]:
        hours = staff.weekly_shift[weekday_key(day)]
        return BookingViolation(
            "outside_shift", f"{staff.name}さんの勤務時間（{hours['open']}〜{hours['close']}）外です"
        )
    return None


def check_customer(customer: Customer, store: Store) -> BookingViolation | None:
    if customer.store_id != store.id:
        return BookingViolation("customer_other_store", "この店舗の顧客ではありません", 404)
    if not customer.is_active:
        return BookingViolation("customer_inactive", "無効化された顧客は予約できません")
    return None


def reserved_counts(
    db: Session, ticket_ids: list[uuid.UUID], exclude_reservation_id: uuid.UUID | None = None
) -> dict[uuid.UUID, int]:
    """確定予約で「利用予定」になっている回数（まだ消化されていない分）。"""
    if not ticket_ids:
        return {}
    stmt = (
        select(Reservation.customer_ticket_id, func.count(Reservation.id))
        .where(Reservation.customer_ticket_id.in_(ticket_ids), Reservation.status == ReservationStatus.confirmed)
        .group_by(Reservation.customer_ticket_id)
    )
    if exclude_reservation_id is not None:
        stmt = stmt.where(Reservation.id != exclude_reservation_id)
    return dict(db.execute(stmt).all())


def check_ticket(
    db: Session,
    ticket: CustomerTicket,
    customer: Customer,
    start_at: datetime,
    now: datetime,
    exclude_reservation_id: uuid.UUID | None = None,
) -> BookingViolation | None:
    """利用予定のチケット。呼び出し側で行ロック（FOR UPDATE）を取ってから呼ぶ。"""
    if ticket.customer_id != customer.id:
        return BookingViolation("ticket_not_found", "指定されたチケットが見つかりません", 404)
    if ticket.status != TicketStatus.active:
        return BookingViolation("ticket_invalid", "このチケットは使えません（使い切り・期限切れ）")
    day = business_date_of(start_at)
    if ticket.expires_at and (ticket.expires_at < business_date_of(now) or ticket.expires_at < day):
        return BookingViolation("ticket_expired", "予約日がチケットの有効期限を過ぎています")
    reserved = reserved_counts(db, [ticket.id], exclude_reservation_id).get(ticket.id, 0)
    if reserved >= ticket.remaining_count:
        return BookingViolation(
            "ticket_no_remaining",
            f"このチケットの残り{ticket.remaining_count}回はすべて他の予約で使う予定です",
        )
    return None


def check_overlap(
    db: Session, staff_id: uuid.UUID, start_at: datetime, end_at: datetime, exclude: uuid.UUID | None = None
) -> BookingViolation | None:
    stmt = select(Reservation.id).where(
        Reservation.staff_id == staff_id,
        Reservation.status.in_(ACTIVE_STATUSES),
        Reservation.start_at < end_at,
        Reservation.end_at > start_at,
    )
    if exclude is not None:
        stmt = stmt.where(Reservation.id != exclude)
    if db.execute(stmt).first() is None:
        return None
    return BookingViolation("overlap", "同じスタッフの別の予約と時間が重なっています", 409)


def check_customer_overlap(
    db: Session, customer: Customer, start_at: datetime, end_at: datetime, exclude: uuid.UUID | None = None
) -> BookingViolation | None:
    """同じお客様が同じ時間に 2 件入らないようにする。

    予約アプリのアカウントに紐付いていれば、他店舗の顧客レコードの予約も対象にする（同じ人なので）。
    """
    same_person = Reservation.customer_id == customer.id
    if customer.customer_account_id is not None:
        linked = select(Customer.id).where(Customer.customer_account_id == customer.customer_account_id)
        same_person = same_person | Reservation.customer_id.in_(linked)
    stmt = select(Reservation.id).where(
        same_person,
        Reservation.status.in_(ACTIVE_STATUSES),
        Reservation.start_at < end_at,
        Reservation.end_at > start_at,
    )
    if exclude is not None:
        stmt = stmt.where(Reservation.id != exclude)
    if db.execute(stmt).first() is None:
        return None
    return BookingViolation("customer_overlap", "このお客様は同じ時間に別の予約があります", 409)


def check_customer_window(store: Store, start_at: datetime, now: datetime) -> BookingViolation | None:
    settings = booking_settings_of(store.booking_settings)
    if start_at < now + timedelta(minutes=settings.min_lead_minutes):
        return BookingViolation("lead_time", "直前のため予約できません")
    if (business_date_of(start_at) - business_date_of(now)).days > settings.max_advance_days:
        return BookingViolation("too_far", "予約できる期間を過ぎています")
    return None


def check_web_publication(store: Store, staff: User | None) -> BookingViolation | None:
    if not store.is_active or not store.web_booking_enabled:
        return BookingViolation("store_not_bookable", "Web 予約を受け付けていない店舗です", 404)
    if not store.business_hours:
        return BookingViolation("store_hours_unset", "営業時間が未設定です")
    if staff is not None and not staff.web_bookable:
        return BookingViolation("staff_not_bookable", "Web 予約で指名できないスタッフです", 404)
    return None


def find_violations(
    db: Session,
    *,
    mode: Mode,
    store: Store,
    staff: User,
    start_at: datetime,
    end_at: datetime,
    now: datetime,
    customer: Customer | None = None,
    ticket: CustomerTicket | None = None,
    exclude_reservation_id: uuid.UUID | None = None,
    check_time: bool = True,
) -> list[BookingViolation]:
    """予約できない理由をすべて返す（空なら予約できる）。check_time=False は時間を動かさない変更用。"""
    checks: list[BookingViolation | None] = [check_staff(staff, store)]
    if customer is not None:
        checks.append(check_customer(customer, store))
        if ticket is not None:
            checks.append(check_ticket(db, ticket, customer, start_at, now, exclude_reservation_id))
    if check_time:
        checks += [
            check_not_past_date(start_at, now),
            check_same_day(start_at, end_at),
            check_store_closed_day(store, start_at),
            check_day_closed(db, store, start_at),
            check_staff_shift(staff, start_at, end_at),
        ]
        if mode == "customer":
            checks += [
                check_web_publication(store, staff),
                check_business_hours(store, start_at, end_at),
                check_customer_window(store, start_at, now),
            ]
        checks.append(check_overlap(db, staff.id, start_at, end_at, exclude_reservation_id))
        if customer is not None:
            checks.append(check_customer_overlap(db, customer, start_at, end_at, exclude_reservation_id))
    return [violation for violation in checks if violation is not None]
