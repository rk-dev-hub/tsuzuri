"""営業日・曜日・営業時間・シフト・有効期限は、サーバーや DB のタイムゾーンに関わらず JST で判定する。"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def now_jst() -> datetime:
    return datetime.now(JST)


def jst_today() -> date:
    return now_jst().date()


def business_date_of(moment: datetime) -> date:
    return moment.astimezone(JST).date()


def business_day_range(business_date: date) -> tuple[datetime, datetime]:
    """JST の 0:00 から翌日 0:00（終端は含まない）。"""
    start = datetime.combine(business_date, time.min, tzinfo=JST)
    return start, start + timedelta(days=1)


def at_time(day: date, hhmm: str) -> datetime:
    hour, minute = (int(part) for part in hhmm.split(":"))
    return datetime.combine(day, time(hour=hour, minute=minute), tzinfo=JST)


def weekday_key(day: date) -> str:
    return WEEKDAYS[day.weekday()]


def day_window(hours: dict | None, day: date) -> tuple[datetime, datetime] | None:
    """曜日別の営業時間・勤務パターンから、その日の時間帯（休み・未設定は None）。"""
    if not hours:
        return None
    entry = hours.get(weekday_key(day))
    if not entry:
        return None
    return at_time(day, entry["open"]), at_time(day, entry["close"])


def jst_date_sql(column):
    """SQL 上で JST の日付にする（GROUP BY でも同じ式になるよう、タイムゾーンは定数で埋め込む）。"""
    from sqlalchemy import func, literal_column

    return func.date(func.timezone(literal_column("'Asia/Tokyo'"), column))
