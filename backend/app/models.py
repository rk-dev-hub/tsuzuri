"""DB モデル。設計は docs/03-database.md（非公開）と同じ。"""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base

NO_OVERLAP_CONSTRAINT = "reservations_no_overlap_per_staff"
NO_CUSTOMER_OVERLAP_CONSTRAINT = "reservations_no_overlap_per_customer"


class Role(enum.StrEnum):
    admin = "admin"
    staff = "staff"


class ReservationStatus(enum.StrEnum):
    confirmed = "confirmed"
    completed = "completed"
    cancelled = "cancelled"
    no_show = "no_show"


class ReservationSource(enum.StrEnum):
    manual = "manual"
    phone = "phone"
    web = "web"


class TicketStatus(enum.StrEnum):
    active = "active"
    completed = "completed"
    expired = "expired"


class UsageReason(enum.StrEnum):
    visit = "visit"
    no_show = "no_show"
    expired = "expired"


class NoteKind(enum.StrEnum):
    counseling = "counseling"
    session = "session"
    condition = "condition"
    goal = "goal"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _updated() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Store(Base):
    __tablename__ = "stores"
    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(100))
    address: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(30))
    business_hours: Mapped[dict | None] = mapped_column(JSONB)
    web_booking_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    booking_settings: Mapped[dict | None] = mapped_column(JSONB)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(role = 'admin' AND store_id IS NULL) OR (role = 'staff' AND store_id IS NOT NULL)",
            name="users_role_store",
        ),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    store_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stores.id"))
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(10))
    weekly_shift: Mapped[dict | None] = mapped_column(JSONB)
    web_bookable: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    totp_secret_enc: Mapped[str | None] = mapped_column(Text)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()

    store: Mapped[Store | None] = relationship(lazy="joined")

    @property
    def is_admin(self) -> bool:
        return self.role == Role.admin


class CustomerAccount(Base):
    __tablename__ = "customer_accounts"
    id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    name: Mapped[str | None] = mapped_column(String(100))
    name_kana: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(30))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class CustomerLoginCode(Base):
    __tablename__ = "customer_login_codes"
    id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(CITEXT, index=True)
    code_hash: Mapped[str] = mapped_column(String(128))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("store_id", "customer_account_id", name="customers_store_account"),
        Index("customers_store_kana", "store_id", "name_kana"),
        Index("customers_store_phone", "store_id", "phone"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stores.id"))
    customer_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customer_accounts.id"))
    name: Mapped[str] = mapped_column(String(100))
    name_kana: Mapped[str | None] = mapped_column(String(100))
    gender: Mapped[str | None] = mapped_column(String(12))
    birth_date: Mapped[date | None] = mapped_column(Date)
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(CITEXT, index=True)
    address: Mapped[str | None] = mapped_column(String(255))
    referral_source: Mapped[str | None] = mapped_column(String(50))
    rank: Mapped[str | None] = mapped_column(String(30))
    caution: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()

    account: Mapped[CustomerAccount | None] = relationship(lazy="joined")


class CustomerNote(Base):
    __tablename__ = "customer_notes"
    id: Mapped[uuid.UUID] = _uuid_pk()
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(20), default=NoteKind.session)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()

    author: Mapped[User] = relationship(lazy="joined", innerjoin=True)


class BusinessSettings(Base):
    __tablename__ = "business_settings"
    __table_args__ = (CheckConstraint("id = 1", name="business_settings_singleton"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    business_name: Mapped[str | None] = mapped_column(String(100))
    icon_data: Mapped[bytes | None] = mapped_column(LargeBinary)
    icon_content_type: Mapped[str | None] = mapped_column(String(30))
    mail_from_name: Mapped[str | None] = mapped_column(String(100))
    mail_reply_to: Mapped[str | None] = mapped_column(String(255))
    mail_templates: Mapped[dict | None] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = _updated()


class TicketPlan(Base):
    __tablename__ = "ticket_plans"
    __table_args__ = (
        CheckConstraint("total_count BETWEEN 1 AND 100", name="ticket_plans_count"),
        CheckConstraint("price >= 0", name="ticket_plans_price"),
        CheckConstraint("duration_minutes BETWEEN 10 AND 480", name="ticket_plans_duration"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stores.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    total_count: Mapped[int] = mapped_column(Integer)
    price: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    valid_days: Mapped[int | None] = mapped_column(Integer)
    web_bookable: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class CustomerTicket(Base):
    __tablename__ = "customer_tickets"
    __table_args__ = (
        CheckConstraint("remaining_count >= 0 AND remaining_count <= total_count", name="customer_tickets_count"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    ticket_plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ticket_plans.id"))
    purchased_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[date | None] = mapped_column(Date)
    total_count: Mapped[int] = mapped_column(Integer)
    remaining_count: Mapped[int] = mapped_column(Integer)
    price_paid: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default=TicketStatus.active)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()

    plan: Mapped[TicketPlan] = relationship(lazy="joined", innerjoin=True)


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="reservations_time_order"),
        Index("reservations_store_start", "store_id", "start_at"),
        Index("reservations_customer_start", "customer_id", "start_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stores.id"))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    customer_ticket_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customer_tickets.id"), index=True)
    customer_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customer_accounts.id"))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(12), default=ReservationStatus.confirmed)
    source: Mapped[str] = mapped_column(String(10), default=ReservationSource.manual)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()

    customer: Mapped[Customer] = relationship(lazy="joined", innerjoin=True)
    staff: Mapped[User] = relationship(lazy="joined", innerjoin=True, foreign_keys=[staff_id])
    ticket: Mapped[CustomerTicket] = relationship(lazy="joined", innerjoin=True)


class Visit(Base):
    __tablename__ = "visits"
    __table_args__ = (Index("visits_store_visited", "store_id", "visited_at"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stores.id"))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reservations.id"), unique=True)
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    visited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    total_amount: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created()

    items: Mapped[list["VisitItem"]] = relationship(
        back_populates="visit", cascade="all, delete-orphan", lazy="selectin"
    )
    staff: Mapped[User] = relationship(lazy="joined", innerjoin=True, foreign_keys=[staff_id])


class VisitItem(Base):
    __tablename__ = "visit_items"
    id: Mapped[uuid.UUID] = _uuid_pk()
    visit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("visits.id", ondelete="CASCADE"), index=True)
    item_name_snapshot: Mapped[str] = mapped_column(String(100))
    price_snapshot: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer, default=1)

    visit: Mapped[Visit] = relationship(back_populates="items")


class TicketUsage(Base):
    __tablename__ = "ticket_usages"
    __table_args__ = (Index("ticket_usages_used_at", "used_at"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    customer_ticket_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customer_tickets.id"), index=True)
    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("visits.id", ondelete="CASCADE"))
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reservations.id"))
    reason: Mapped[str] = mapped_column(String(12))
    amount: Mapped[int] = mapped_column(Integer)
    used_count: Mapped[int] = mapped_column(Integer)
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DailyClosing(Base):
    __tablename__ = "daily_closings"
    __table_args__ = (UniqueConstraint("store_id", "business_date", name="daily_closings_store_date"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    store_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stores.id"))
    business_date: Mapped[date] = mapped_column(Date)
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("audit_logs_created", "created_at"), Index("audit_logs_store", "store_id", "created_at"))
    id: Mapped[uuid.UUID] = _uuid_pk()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    actor_label: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(50))
    target_type: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(64))
    store_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stores.id"))
    detail: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()


class FollowUpDismissal(Base):
    __tablename__ = "follow_up_dismissals"
    id: Mapped[uuid.UUID] = _uuid_pk()
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    reason: Mapped[str] = mapped_column(String(30))
    dismissed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    dismissed_until: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()


class AiBriefing(Base):
    __tablename__ = "ai_briefings"
    id: Mapped[uuid.UUID] = _uuid_pk()
    reservation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reservations.id", ondelete="CASCADE"), unique=True)
    input_hash: Mapped[str] = mapped_column(String(64))
    content: Mapped[dict] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(10))
    model: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = _created()


class AiUsageLog(Base):
    __tablename__ = "ai_usage_logs"
    __table_args__ = (Index("ai_usage_user_created", "user_id", "created_at"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    task: Mapped[str] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(60))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean)
    fallback: Mapped[bool] = mapped_column(Boolean)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _created()
