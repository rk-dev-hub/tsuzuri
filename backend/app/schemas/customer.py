"""顧客向け予約アプリ（Shiori）用の入出力。スタッフ用スキーマ（ランク・前受金など）を顧客に返さないよう分ける。"""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field

from app.schemas.hours import BookingSettings


class LoginCodeRequest(BaseModel):
    email: EmailStr


class LoginCodeVerify(BaseModel):
    email: EmailStr
    # 6桁の数字
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class CustomerToken(BaseModel):
    access_token: str
    token_type: str = "bearer"


class CustomerAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    name: str | None = None
    name_kana: str | None = None
    phone: str | None = None
    last_login_at: datetime | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def profile_completed(self) -> bool:
        """予約するには氏名と電話番号が必要（店舗が本人に連絡できるようにするため）。"""
        return bool(self.name and self.phone)


class StoreSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    address: str | None = None
    phone: str | None = None


class StoreDetailOut(StoreSummaryOut):
    business_hours: dict | None = None
    booking_settings: BookingSettings


class StoreStaffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class AvailabilityOut(BaseModel):
    date: date
    slots: list[datetime]


class DayAvailabilityOut(BaseModel):
    date: date
    available: bool


class AvailabilityDaysOut(BaseModel):
    days: list[DayAvailabilityOut]


class CustomerTicketOut(BaseModel):
    """保有チケット（単発・回数券）。金額（前受金）は顧客向けには出さない。"""

    id: uuid.UUID
    store_id: uuid.UUID
    store_name: str
    ticket_plan_id: uuid.UUID
    plan_name: str
    duration_minutes: int
    # 購入時の回数。1 なら単発、2 以上なら回数券（コース）
    total_count: int
    remaining_count: int
    # 新しい予約に使える回数（残回数 − 確定済みの予約で利用予定の回数）
    bookable_count: int
    expires_at: date | None = None


class CustomerReservationCreate(BaseModel):
    store_id: uuid.UUID
    start_at: datetime
    # 予約はチケット（単発・回数券）を使う。終了時刻はチケットプランの所要時間からサーバーが決める
    ticket_plan_id: uuid.UUID
    # 指名しない場合は null（サーバーが担当を割り当てる）
    staff_id: uuid.UUID | None = None
    # 店舗へのご要望（店舗側の予約詳細に表示される）。空文字は未入力として扱う
    notes: str | None = Field(default=None, max_length=500)


class CustomerReservationOut(BaseModel):
    id: uuid.UUID
    store_id: uuid.UUID
    store_name: str
    store_phone: str | None = None
    start_at: datetime
    end_at: datetime
    status: str
    ticket_plan_name: str | None = None
    staff_name: str | None = None
    # キャンセル期限内で、まだ確定状態の予約だけ顧客自身でキャンセルできる
    cancellable: bool


class DaySlotsOut(BaseModel):
    date: date
    slots: list[datetime]


class AvailabilityRangeOut(BaseModel):
    days: list[DaySlotsOut]


class BrandingOut(BaseModel):
    business_name: str
    has_icon: bool
    icon_version: str | None = None
