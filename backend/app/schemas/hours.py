"""曜日ごとの営業時間・勤務パターン（同じ形）と、Web 予約の受付条件。"""

import re

from pydantic import BaseModel, Field, RootModel, field_validator, model_validator

from app.core.timezone import WEEKDAYS

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class DayHours(BaseModel):
    open: str
    close: str

    @field_validator("open", "close")
    @classmethod
    def _format(cls, value: str) -> str:
        if not _HHMM.match(value):
            raise ValueError("時刻は HH:MM で入力してください")
        if int(value[3:]) % 5 != 0:
            raise ValueError("時刻は 5 分単位で入力してください")
        return value

    @model_validator(mode="after")
    def _order(self) -> "DayHours":
        if self.open >= self.close:
            raise ValueError("終了時刻は開始時刻より後にしてください")
        return self


class WeeklyHours(RootModel[dict[str, DayHours | None]]):
    @field_validator("root")
    @classmethod
    def _keys(cls, value: dict[str, DayHours | None]) -> dict[str, DayHours | None]:
        unknown = set(value) - set(WEEKDAYS)
        if unknown:
            raise ValueError("曜日は mon〜sun で指定してください")
        return value

    def to_json(self) -> dict:
        return {key: (day.model_dump() if day else None) for key, day in self.root.items()}


class BookingSettings(BaseModel):
    slot_interval_minutes: int = Field(default=30, ge=10, le=120)
    min_lead_minutes: int = Field(default=120, ge=0, le=60 * 24 * 7)
    max_advance_days: int = Field(default=60, ge=1, le=180)
    cancel_deadline_hours: int = Field(default=24, ge=0, le=24 * 14)

    @field_validator("slot_interval_minutes")
    @classmethod
    def _step(cls, value: int) -> int:
        if value % 5 != 0:
            raise ValueError("刻みは 5 分単位にしてください")
        return value


def booking_settings_of(raw: dict | None) -> BookingSettings:
    try:
        return BookingSettings(**(raw or {}))
    except ValueError:
        return BookingSettings()
