"""チケット（回数券）の付与・消化・失効と前受金。"""

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.amounts import deferred_amount
from app.core.timezone import business_day_range, jst_today
from app.models import (
    Customer,
    CustomerTicket,
    TicketPlan,
    TicketStatus,
    TicketUsage,
    UsageReason,
    User,
)
from app.services import audit
from app.services.booking_rules import reserved_counts
from app.services.errors import ServiceError


def grant(db: Session, customer: Customer, plan: TicketPlan, actor: User) -> CustomerTicket:
    """購入記録（常に全額支払い済み）。購入時の回数・価格をスナップショットする。"""
    if plan.store_id != customer.store_id:
        raise ServiceError("この店舗のチケットプランではありません", 404, "not_found")
    if not plan.is_active:
        raise ServiceError("無効なチケットプランは付与できません")
    if not customer.is_active:
        raise ServiceError("無効化された顧客には付与できません")
    ticket = CustomerTicket(
        customer_id=customer.id,
        ticket_plan_id=plan.id,
        expires_at=jst_today() + timedelta(days=plan.valid_days) if plan.valid_days else None,
        total_count=plan.total_count,
        remaining_count=plan.total_count,
        price_paid=plan.price,
        status=TicketStatus.active,
        created_by=actor.id,
    )
    db.add(ticket)
    db.flush()
    audit.record(
        db,
        actor,
        "ticket.grant",
        "customer_ticket",
        ticket.id,
        store_id=customer.store_id,
        detail={"customer_id": str(customer.id), "plan": plan.name, "price": plan.price, "count": plan.total_count},
    )
    return ticket


def deferred_of(ticket: CustomerTicket) -> int:
    if ticket.status != TicketStatus.active:
        return 0
    return deferred_amount(ticket.price_paid, ticket.remaining_count, ticket.total_count)


def consumption_amount(ticket: CustomerTicket, used_count: int) -> int:
    before = deferred_amount(ticket.price_paid, ticket.remaining_count, ticket.total_count)
    after = deferred_amount(ticket.price_paid, ticket.remaining_count - used_count, ticket.total_count)
    return before - after


def consume(
    db: Session,
    ticket: CustomerTicket,
    *,
    reason: UsageReason,
    as_of: date,
    visit_id: uuid.UUID | None = None,
    reservation_id: uuid.UUID | None = None,
    used_at: datetime | None = None,
) -> TicketUsage:
    """1 回分を消化し、前受金の差額を売上へ振り替える。期限は as_of（予約由来なら予約日）で判定。"""
    if ticket.status != TicketStatus.active:
        raise ServiceError("このチケットは使えません（使い切り・期限切れ）")
    if ticket.expires_at and ticket.expires_at < as_of:
        raise ServiceError("チケットの有効期限が切れています")
    if ticket.remaining_count < 1:
        raise ServiceError("チケットの残回数がありません")
    amount = consumption_amount(ticket, 1)
    ticket.remaining_count -= 1
    if ticket.remaining_count == 0:
        ticket.status = TicketStatus.completed
    usage = TicketUsage(
        customer_ticket_id=ticket.id,
        visit_id=visit_id,
        reservation_id=reservation_id,
        reason=reason,
        used_count=1,
        amount=amount,
    )
    if used_at is not None:
        usage.used_at = used_at
    db.add(usage)
    return usage


def cancel_usage(db: Session, usage: TicketUsage) -> None:
    ticket = db.get(CustomerTicket, usage.customer_ticket_id, with_for_update=True)
    if ticket is not None:
        ticket.remaining_count += usage.used_count
        if ticket.status == TicketStatus.completed and ticket.remaining_count > 0:
            ticket.status = TicketStatus.active
    db.delete(usage)


def pick_fefo(
    db: Session, customer: Customer, plan_id: uuid.UUID, day: date, *, need_bookable: bool
) -> CustomerTicket | None:
    """同じプランのチケットのうち、期限の近い方（期限なしは最後）→ 購入の古い方から 1 枚。行ロックを取る。"""
    stmt = (
        select(CustomerTicket)
        .where(
            CustomerTicket.customer_id == customer.id,
            CustomerTicket.ticket_plan_id == plan_id,
            CustomerTicket.status == TicketStatus.active,
            CustomerTicket.remaining_count > 0,
        )
        .order_by(CustomerTicket.expires_at.asc().nulls_last(), CustomerTicket.purchased_at, CustomerTicket.id)
        .with_for_update(of=CustomerTicket)
    )
    tickets = list(db.execute(stmt).unique().scalars().all())
    reserved = reserved_counts(db, [ticket.id for ticket in tickets]) if need_bookable else {}
    for ticket in tickets:
        if ticket.expires_at is not None and ticket.expires_at < day:
            continue
        if ticket.remaining_count - reserved.get(ticket.id, 0) >= 1:
            return ticket
    return None


def expire_overdue(
    db: Session, *, store_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None, today: date | None = None
) -> int:
    """期限切れの未使用分を失効させ、前受金を期限翌日 0:00 の「期限切れ失効分」として計上する。

    確定予約が使う予定の回数は、あとで消化できるよう残す。定期実行は持たず、
    レポート・顧客のチケット表示・締め・ダッシュボードの表示時に呼ぶ。戻り値は失効させたチケット数。
    """
    today = today or jst_today()
    stmt = (
        select(CustomerTicket)
        .where(
            CustomerTicket.remaining_count > 0,
            CustomerTicket.expires_at.is_not(None),
            CustomerTicket.expires_at < today,
            CustomerTicket.status.in_((TicketStatus.active, TicketStatus.expired)),
        )
        .with_for_update(of=CustomerTicket)
    )
    if store_id is not None:
        stmt = stmt.join(Customer, Customer.id == CustomerTicket.customer_id).where(Customer.store_id == store_id)
    if customer_id is not None:
        stmt = stmt.where(CustomerTicket.customer_id == customer_id)
    tickets = list(db.execute(stmt).unique().scalars().all())
    reserved = reserved_counts(db, [ticket.id for ticket in tickets])
    expired = 0
    for ticket in tickets:
        forfeit = ticket.remaining_count - reserved.get(ticket.id, 0)
        if forfeit <= 0 or ticket.expires_at is None:
            continue
        lapsed_at, _ = business_day_range(ticket.expires_at + timedelta(days=1))
        db.add(
            TicketUsage(
                customer_ticket_id=ticket.id,
                reason=UsageReason.expired,
                used_count=forfeit,
                amount=consumption_amount(ticket, forfeit),
                used_at=lapsed_at,
            )
        )
        ticket.remaining_count -= forfeit
        if ticket.remaining_count == 0:
            ticket.status = TicketStatus.expired
        expired += 1
    db.flush()
    return expired
