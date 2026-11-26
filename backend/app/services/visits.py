"""来店記録（予約の完了・フリー来店）と無断キャンセルの消化。"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timezone import business_date_of, jst_today, now_jst
from app.models import (
    Customer,
    CustomerTicket,
    Reservation,
    Store,
    TicketPlan,
    TicketUsage,
    UsageReason,
    User,
    Visit,
    VisitItem,
)
from app.services import audit, tickets
from app.services.booking_rules import check_customer, check_staff, is_day_closed
from app.services.errors import ServiceError


def visit_from_reservation(db: Session, reservation: Reservation, actor: User) -> Visit:
    """予約の完了 = 来店実績の確定。来店記録・明細・チケット消化を同じトランザクションで作る。"""
    ticket = db.get(CustomerTicket, reservation.customer_ticket_id, with_for_update=True)
    if ticket is None:
        raise ServiceError("利用予定のチケットが見つかりません", 404, "not_found")
    plan = db.get(TicketPlan, ticket.ticket_plan_id)
    visit = Visit(
        store_id=reservation.store_id,
        customer_id=reservation.customer_id,
        reservation_id=reservation.id,
        staff_id=reservation.staff_id,
        visited_at=reservation.start_at,
        created_by=actor.id,
    )
    db.add(visit)
    db.flush()
    usage = tickets.consume(
        db,
        ticket,
        reason=UsageReason.visit,
        as_of=business_date_of(reservation.start_at),
        visit_id=visit.id,
        used_at=reservation.start_at,
    )
    visit.items.append(VisitItem(item_name_snapshot=plan.name if plan else "チケット", price_snapshot=usage.amount))
    visit.total_amount = usage.amount
    return visit


def revert_reservation_visit(db: Session, reservation: Reservation) -> None:
    visit = db.execute(select(Visit).where(Visit.reservation_id == reservation.id)).scalars().first()
    if visit is None:
        return
    for usage in db.execute(select(TicketUsage).where(TicketUsage.visit_id == visit.id)).scalars().all():
        tickets.cancel_usage(db, usage)
    db.delete(visit)
    db.flush()


def record_no_show(db: Session, reservation: Reservation) -> None:
    """無断キャンセル: 来店記録は作らず 1 回消化し、予約日の「無断キャンセル分」として計上する。"""
    ticket = db.get(CustomerTicket, reservation.customer_ticket_id, with_for_update=True)
    if ticket is None:
        raise ServiceError("利用予定のチケットが見つかりません", 404, "not_found")
    tickets.consume(
        db,
        ticket,
        reason=UsageReason.no_show,
        as_of=business_date_of(reservation.start_at),
        reservation_id=reservation.id,
        used_at=reservation.start_at,
    )


def revert_no_show(db: Session, reservation: Reservation) -> None:
    for usage in (
        db.execute(
            select(TicketUsage).where(
                TicketUsage.reservation_id == reservation.id, TicketUsage.reason == UsageReason.no_show
            )
        )
        .scalars()
        .all()
    ):
        tickets.cancel_usage(db, usage)


def create_walk_in(
    db: Session,
    *,
    store: Store,
    customer: Customer,
    staff: User,
    plan_id: uuid.UUID,
    notes: str | None,
    actor: User,
) -> Visit:
    """予約なしの来店。チケットの消化が必須（同じプランが複数あれば FEFO）。今日の営業日に計上する。"""
    for violation in (check_customer(customer, store), check_staff(staff, store)):
        if violation:
            raise ServiceError(violation.message, violation.status_code, violation.code)
    today = jst_today()
    if is_day_closed(db, store.id, today):
        raise ServiceError("本日はすでに営業を終了しているため記録できません", 422, "day_closed")
    ticket = tickets.pick_fefo(db, customer, plan_id, today, need_bookable=True)
    if ticket is None:
        raise ServiceError("このプランで使えるチケットがありません（予約で使う予定の分を除く）", 422, "no_ticket")
    visit = Visit(
        store_id=store.id,
        customer_id=customer.id,
        staff_id=staff.id,
        visited_at=now_jst(),
        notes=notes,
        created_by=actor.id,
    )
    db.add(visit)
    db.flush()
    usage = tickets.consume(db, ticket, reason=UsageReason.visit, as_of=today, visit_id=visit.id)
    visit.items.append(VisitItem(item_name_snapshot=ticket.plan.name, price_snapshot=usage.amount))
    visit.total_amount = usage.amount
    audit.record(
        db,
        actor,
        "visit.walk_in",
        "visit",
        visit.id,
        store_id=store.id,
        detail={"customer_id": str(customer.id), "plan": ticket.plan.name, "amount": usage.amount},
    )
    return visit
