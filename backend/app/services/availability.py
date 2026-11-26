"""顧客向け予約アプリに出す「空き枠」の算出。

予約を確定するときは同じ条件を
services/booking_rules.py で再検証する（表示した枠と実際に予約できる枠をずらさないため）。

返すのは開始時刻だけで、どのスタッフが空いているか・なぜ空いていないかは返さない
（顧客に他人の予約やスタッフの休日を推測させないため）。
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timezone import JST, business_date_of, day_window
from app.models import DailyClosing, Reservation, Store, User
from app.schemas.hours import BookingSettings, booking_settings_of
from app.services.booking_rules import ACTIVE_STATUSES

Window = tuple[datetime, datetime]


@dataclass(frozen=True)
class DayAvailability:
    date: date
    available: bool


@dataclass(frozen=True)
class DaySlots:
    date: date
    slots: list[datetime]


def candidate_staff(db: Session, store: Store, staff: User | None = None) -> list[User]:
    """指名ありならそのスタッフだけ、指名なしなら店舗のWeb予約対象スタッフ全員。"""
    if staff is not None:
        return [staff]
    stmt = (
        select(User)
        .where(User.store_id == store.id, User.is_active.is_(True), User.web_bookable.is_(True))
        .order_by(User.name)
    )
    return list(db.execute(stmt).scalars().all())


def _staff_windows(staff_list: list[User], store_window: Window, day: date) -> dict[uuid.UUID, Window]:
    """スタッフごとの稼働時間帯。勤務パターン未設定なら店舗の営業時間に従い、
    設定済みならその曜日の勤務時間を店舗の営業時間と重なる範囲に切り詰める。休日のスタッフは外す。"""
    windows: dict[uuid.UUID, Window] = {}
    for staff in staff_list:
        if staff.weekly_shift:
            shift = day_window(staff.weekly_shift, day)
            if shift is None:
                continue
            start, end = max(shift[0], store_window[0]), min(shift[1], store_window[1])
        else:
            start, end = store_window
        if start < end:
            windows[staff.id] = (start, end)
    return windows


def _slot_starts(store_window: Window, duration: timedelta, settings: BookingSettings, now: datetime) -> list[datetime]:
    """開店から刻み幅ごとに、所要時間が閉店までに収まる開始時刻を並べる（直前締切より後のものだけ）。"""
    open_at, close_at = store_window
    earliest = now + timedelta(minutes=settings.min_lead_minutes)
    step = timedelta(minutes=settings.slot_interval_minutes)

    starts: list[datetime] = []
    cursor = open_at
    while cursor + duration <= close_at:
        if cursor >= earliest:
            starts.append(cursor)
        cursor += step
    return starts


def _fetch_reservations(
    db: Session, staff_ids: list[uuid.UUID], range_start: datetime, range_end: datetime
) -> dict[uuid.UUID, list[Window]]:
    """対象スタッフの、期間に重なる予約（枠を占有するもの）をまとめて取得する。"""
    if not staff_ids:
        return {}
    stmt = select(Reservation.staff_id, Reservation.start_at, Reservation.end_at).where(
        Reservation.staff_id.in_(staff_ids),
        Reservation.status.in_(ACTIVE_STATUSES),
        Reservation.start_at < range_end,
        Reservation.end_at > range_start,
    )
    booked: dict[uuid.UUID, list[Window]] = defaultdict(list)
    for staff_id, start_at, end_at in db.execute(stmt).all():
        booked[staff_id].append((start_at, end_at))
    return booked


def _fetch_closed_dates(db: Session, store: Store, date_from: date, date_to: date) -> set[date]:
    stmt = select(DailyClosing.business_date).where(
        DailyClosing.store_id == store.id,
        DailyClosing.business_date >= date_from,
        DailyClosing.business_date <= date_to,
    )
    return set(db.execute(stmt).scalars().all())


def _is_free(window: Window, slot: Window, booked: list[Window]) -> bool:
    if slot[0] < window[0] or slot[1] > window[1]:
        return False
    return not any(start < slot[1] and end > slot[0] for start, end in booked)


def _slots_for_day(
    *,
    day: date,
    store: Store,
    settings: BookingSettings,
    staff_list: list[User],
    duration: timedelta,
    now: datetime,
    closed_dates: set[date],
    booked: dict[uuid.UUID, list[Window]],
) -> list[datetime]:
    today = business_date_of(now)
    if day < today or (day - today).days > settings.max_advance_days:
        return []
    if day in closed_dates:
        return []

    store_window = day_window(store.business_hours, day)
    if store_window is None:
        return []

    windows = _staff_windows(staff_list, store_window, day)
    if not windows:
        return []

    slots = []
    for start_at in _slot_starts(store_window, duration, settings, now):
        slot = (start_at, start_at + duration)
        if any(_is_free(window, slot, booked.get(staff_id, [])) for staff_id, window in windows.items()):
            slots.append(start_at)
    return slots


def list_available_slots(
    db: Session,
    *,
    store: Store,
    target_date: date,
    duration_minutes: int,
    staff: User | None,
    now: datetime,
) -> list[datetime]:
    """指定日の予約可能な開始時刻（JST）。"""
    settings = booking_settings_of(store.booking_settings)
    staff_list = candidate_staff(db, store, staff)
    if not staff_list:
        return []

    duration = timedelta(minutes=duration_minutes)
    day_start = datetime.combine(target_date, time.min, tzinfo=JST)
    booked = _fetch_reservations(db, [member.id for member in staff_list], day_start, day_start + timedelta(days=1))
    return _slots_for_day(
        day=target_date,
        store=store,
        settings=settings,
        staff_list=staff_list,
        duration=duration,
        now=now,
        closed_dates=_fetch_closed_dates(db, store, target_date, target_date),
        booked=booked,
    )


def list_available_days(
    db: Session,
    *,
    store: Store,
    date_from: date,
    date_to: date,
    duration_minutes: int,
    staff: User | None,
    now: datetime,
) -> list[DayAvailability]:
    """カレンダー表示用に、期間内の各日について枠が1つ以上あるかを返す。
    1日ずつ問い合わせないよう、期間分の予約・営業終了日をまとめて取得する。"""
    settings = booking_settings_of(store.booking_settings)
    staff_list = candidate_staff(db, store, staff)
    days = [date_from + timedelta(days=offset) for offset in range((date_to - date_from).days + 1)]
    if not staff_list:
        return [DayAvailability(date=day, available=False) for day in days]

    duration = timedelta(minutes=duration_minutes)
    range_start = datetime.combine(date_from, time.min, tzinfo=JST)
    range_end = datetime.combine(date_to, time.min, tzinfo=JST) + timedelta(days=1)
    booked = _fetch_reservations(db, [member.id for member in staff_list], range_start, range_end)
    closed_dates = _fetch_closed_dates(db, store, date_from, date_to)

    return [
        DayAvailability(
            date=day,
            available=bool(
                _slots_for_day(
                    day=day,
                    store=store,
                    settings=settings,
                    staff_list=staff_list,
                    duration=duration,
                    now=now,
                    closed_dates=closed_dates,
                    booked=booked,
                )
            ),
        )
        for day in days
    ]


def list_slots_range(
    db: Session,
    *,
    store: Store,
    date_from: date,
    date_to: date,
    duration_minutes: int,
    staff: User | None,
    now: datetime,
) -> list[DaySlots]:
    """期間（最大 14 日）の各日の開始時刻をまとめて返す（顧客アプリの「ひとこと予約」用）。"""
    settings = booking_settings_of(store.booking_settings)
    staff_list = candidate_staff(db, store, staff)
    days = [date_from + timedelta(days=offset) for offset in range((date_to - date_from).days + 1)]
    if not staff_list:
        return [DaySlots(date=day, slots=[]) for day in days]
    range_start = datetime.combine(date_from, time.min, tzinfo=JST)
    range_end = datetime.combine(date_to, time.min, tzinfo=JST) + timedelta(days=1)
    booked = _fetch_reservations(db, [member.id for member in staff_list], range_start, range_end)
    closed_dates = _fetch_closed_dates(db, store, date_from, date_to)
    duration = timedelta(minutes=duration_minutes)
    return [
        DaySlots(
            date=day,
            slots=_slots_for_day(
                day=day,
                store=store,
                settings=settings,
                staff_list=staff_list,
                duration=duration,
                now=now,
                closed_dates=closed_dates,
                booked=booked,
            ),
        )
        for day in days
    ]
