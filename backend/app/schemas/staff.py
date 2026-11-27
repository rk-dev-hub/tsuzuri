"""スタッフ用 API の入出力。"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.hours import BookingSettings, WeeklyHours

Str100 = Field(min_length=1, max_length=100)


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- 認証 ----
class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class MfaIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class TotpEnableIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class PasswordConfirmIn(BaseModel):
    password: str = Field(max_length=256)


class StoreBrief(ORM):
    id: uuid.UUID
    name: str


class MeOut(ORM):
    id: uuid.UUID
    name: str
    email: str
    role: str
    store: StoreBrief | None
    must_change_password: bool
    totp_enabled: bool


class LoginOut(BaseModel):
    mfa_required: bool = False
    user: MeOut | None = None


# ---- 店舗 ----
class StoreIn(BaseModel):
    name: str = Str100
    address: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=30, pattern=r"^[0-9+\-() ]*$")
    business_hours: WeeklyHours | None = None
    web_booking_enabled: bool = False
    booking_settings: BookingSettings | None = None


class StoreUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    address: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=30, pattern=r"^[0-9+\-() ]*$")
    business_hours: WeeklyHours | None = None
    web_booking_enabled: bool | None = None
    booking_settings: BookingSettings | None = None
    is_active: bool | None = None


class StoreOut(ORM):
    id: uuid.UUID
    name: str
    address: str | None
    phone: str | None
    business_hours: dict | None
    web_booking_enabled: bool
    booking_settings: BookingSettings
    is_active: bool

    @field_validator("booking_settings", mode="before")
    @classmethod
    def _defaults(cls, value):
        return BookingSettings(**(value or {}))


# ---- スタッフ ----
class UserIn(BaseModel):
    name: str = Str100
    email: EmailStr
    password: str = Field(max_length=256)
    role: Literal["admin", "staff"] = "staff"
    store_id: uuid.UUID | None = None
    web_bookable: bool = False


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: EmailStr | None = None
    role: Literal["admin", "staff"] | None = None
    store_id: uuid.UUID | None = None
    web_bookable: bool | None = None
    is_active: bool | None = None


class ResetPasswordIn(BaseModel):
    new_password: str = Field(max_length=256)


class UserOut(ORM):
    id: uuid.UUID
    name: str
    email: str
    role: str
    store_id: uuid.UUID | None
    weekly_shift: dict | None
    web_bookable: bool
    is_active: bool
    must_change_password: bool
    totp_enabled: bool
    last_login_at: datetime | None


# ---- チケットプラン ----
class PlanIn(BaseModel):
    store_id: uuid.UUID
    name: str = Str100
    total_count: int = Field(ge=1, le=100)
    price: int = Field(ge=0, le=10_000_000)
    duration_minutes: int = Field(ge=10, le=480, multiple_of=5)
    valid_days: int | None = Field(default=None, ge=1, le=1095)
    web_bookable: bool = False


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    total_count: int | None = Field(default=None, ge=1, le=100)
    price: int | None = Field(default=None, ge=0, le=10_000_000)
    duration_minutes: int | None = Field(default=None, ge=10, le=480, multiple_of=5)
    valid_days: int | None = Field(default=None, ge=1, le=1095)
    web_bookable: bool | None = None
    is_active: bool | None = None


class PlanOut(ORM):
    id: uuid.UUID
    store_id: uuid.UUID
    name: str
    total_count: int
    price: int
    duration_minutes: int
    valid_days: int | None
    web_bookable: bool
    is_active: bool


# ---- 顧客 ----
Gender = Literal["female", "male", "other", "unanswered"]


class CustomerIn(BaseModel):
    store_id: uuid.UUID | None = None
    name: str = Str100
    name_kana: str | None = Field(default=None, max_length=100)
    gender: Gender | None = None
    birth_date: date | None = None
    phone: str | None = Field(default=None, max_length=30, pattern=r"^[0-9+\-() ]*$")
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=255)
    referral_source: str | None = Field(default=None, max_length=50)
    rank: str | None = Field(default=None, max_length=30)
    caution: str | None = Field(default=None, max_length=2000)

    @field_validator("birth_date")
    @classmethod
    def _birth(cls, value: date | None) -> date | None:
        if value and (value > date.today() or value.year < 1900):
            raise ValueError("生年月日を確認してください")
        return value


class CustomerUpdate(CustomerIn):
    name: str | None = Field(default=None, min_length=1, max_length=100)  # type: ignore[assignment]
    is_active: bool | None = None


class CustomerListItem(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    name: str
    name_kana: str | None
    phone: str | None
    email: str | None
    rank: str | None
    has_caution: bool
    is_active: bool
    visit_count: int
    last_visit: date | None
    next_reservation: datetime | None
    bookable_count: int
    created_at: datetime


class CustomerListOut(BaseModel):
    items: list[CustomerListItem]
    total: int
    page: int
    page_size: int


class CustomerOut(ORM):
    id: uuid.UUID
    store_id: uuid.UUID
    name: str
    name_kana: str | None
    gender: str | None
    birth_date: date | None
    phone: str | None
    email: str | None
    address: str | None
    referral_source: str | None
    rank: str | None
    caution: str | None
    is_active: bool
    created_at: datetime
    account_email: str | None = None
    visit_count: int = 0
    last_visit: date | None = None
    next_reservation: datetime | None = None
    deferred_total: int = 0


class NoteIn(BaseModel):
    kind: Literal["counseling", "session", "condition", "goal"] = "session"
    content: str = Field(min_length=1, max_length=4000)


class NoteOut(ORM):
    id: uuid.UUID
    kind: str
    content: str
    created_at: datetime
    author_id: uuid.UUID
    author_name: str


class CustomerTicketOut(BaseModel):
    id: uuid.UUID
    ticket_plan_id: uuid.UUID
    plan_name: str
    duration_minutes: int
    total_count: int
    remaining_count: int
    reserved_count: int
    bookable_count: int
    price_paid: int
    deferred_revenue: int
    purchased_at: datetime
    expires_at: date | None
    status: str


class GrantIn(BaseModel):
    ticket_plan_id: uuid.UUID


class TimelineEvent(BaseModel):
    kind: Literal["visit", "reservation", "note", "ticket", "no_show"]
    at: datetime
    title: str
    detail: str | None = None
    staff_name: str | None = None
    ref_id: uuid.UUID | None = None
    status: str | None = None


# ---- 予約 ----
class ReservationIn(BaseModel):
    store_id: uuid.UUID
    customer_id: uuid.UUID
    staff_id: uuid.UUID
    customer_ticket_id: uuid.UUID
    start_at: datetime
    source: Literal["manual", "phone"] = "manual"
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("start_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("タイムゾーン付きの日時を指定してください")
        return value


class ReservationUpdate(BaseModel):
    start_at: datetime | None = None
    end_at: datetime | None = None
    staff_id: uuid.UUID | None = None
    customer_ticket_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=500)
    status: Literal["confirmed", "completed", "cancelled", "no_show"] | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("タイムゾーン付きの日時を指定してください")
        return value


class ReservationOut(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    customer_kana: str | None
    customer_has_caution: bool
    staff_id: uuid.UUID
    staff_name: str
    staff_active: bool
    customer_ticket_id: uuid.UUID
    plan_name: str
    ticket_remaining: int
    ticket_total: int
    start_at: datetime
    end_at: datetime
    status: str
    source: str
    notes: str | None
    is_first_visit: bool = False


class StaffDay(BaseModel):
    id: uuid.UUID
    name: str
    is_active: bool
    shift: dict | None
    off: bool
    booked_minutes: int
    available_minutes: int | None


class DaySummaryOut(BaseModel):
    date: date
    store_id: uuid.UUID
    store_hours: dict | None
    holiday: bool
    closed: bool
    past: bool
    reservation_count: int
    staff: list[StaffDay]


class WalkInIn(BaseModel):
    store_id: uuid.UUID
    customer_id: uuid.UUID
    staff_id: uuid.UUID
    ticket_plan_id: uuid.UUID
    notes: str | None = Field(default=None, max_length=500)


class VisitOut(BaseModel):
    id: uuid.UUID
    total_amount: int
    visited_at: datetime


class CloseIn(BaseModel):
    store_id: uuid.UUID
    business_date: date
    complete_unfinished: bool = False


class DismissIn(BaseModel):
    customer_id: uuid.UUID
    reason: str = Field(max_length=30)


# ---- 事業者設定 ----
class TemplateIn(BaseModel):
    subject: str = Field(max_length=200)
    body: str = Field(max_length=5000)


class BusinessSettingsIn(BaseModel):
    business_name: str | None = Field(default=None, max_length=100)
    mail_from_name: str | None = Field(default=None, max_length=100)
    mail_reply_to: EmailStr | None = None
    mail_templates: dict[str, TemplateIn | None] = Field(default_factory=dict)

    @field_validator("mail_from_name", "business_name")
    @classmethod
    def _one_line(cls, value: str | None) -> str | None:
        if value and ("\n" in value or "\r" in value):
            raise ValueError("1 行で入力してください")
        return value.strip() if value else None


class PreviewIn(BaseModel):
    kind: str
    subject: str = Field(max_length=200)
    body: str = Field(max_length=5000)


class AuditOut(ORM):
    id: uuid.UUID
    actor_label: str
    action: str
    target_type: str
    target_id: str | None
    store_id: uuid.UUID | None
    detail: dict | None
    created_at: datetime


# ---- AI ----
class NoteDraftIn(BaseModel):
    customer_id: uuid.UUID
    text: str = Field(min_length=1, max_length=1000)
    kind_hint: Literal["counseling", "session", "condition", "goal"] | None = None


class FollowUpMessageIn(BaseModel):
    customer_id: uuid.UUID
    reason: str = Field(max_length=30)
    tone: Literal["polite", "casual"] = "polite"


class ReportCommentIn(BaseModel):
    store_id: uuid.UUID
    date_from: date = Field(alias="from")
    date_to: date = Field(alias="to")
