"""フォローが必要な顧客の抽出（決定的なルール。AI は使わない）。"""

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.timezone import business_day_range, jst_date_sql, jst_today
from app.models import (
    Customer,
    CustomerTicket,
    FollowUpDismissal,
    Reservation,
    ReservationStatus,
    TicketStatus,
    TicketUsage,
    User,
    Visit,
)
from app.services.booking_rules import reserved_counts

REASONS = {
    "ticket_expiring": ("チケットの期限が近い", 3),
    "interval_overdue": ("いつもより間が空いている", 2),
    "new_no_return": ("初回のあと次の予約がない", 2),
    "ticket_finished": ("回数券を使い切った", 1),
}
DISMISS_DAYS = 30


@dataclass
class FollowUp:
    customer_id: uuid.UUID
    name: str
    name_kana: str | None
    reason: str
    reasons: list[dict] = field(default_factory=list)
    last_visit: date | None = None
    days_since: int | None = None
    visit_count: int = 0
    avg_interval: float | None = None
    detail: dict = field(default_factory=dict)

    @property
    def priority(self) -> int:
        return REASONS[self.reason][1]

    @property
    def label(self) -> str:
        return REASONS[self.reason][0]


def _visit_days(db: Session, store_id: uuid.UUID) -> dict[uuid.UUID, list[date]]:
    day = jst_date_sql(Visit.visited_at)
    rows = db.execute(
        select(Visit.customer_id, day).where(Visit.store_id == store_id).group_by(Visit.customer_id, day).order_by(day)
    ).all()
    result: dict[uuid.UUID, list[date]] = {}
    for customer_id, d in rows:
        result.setdefault(customer_id, []).append(d)
    return result


def find(db: Session, store_id: uuid.UUID, today: date | None = None) -> list[FollowUp]:
    today = today or jst_today()
    customers = {
        c.id: c
        for c in db.execute(select(Customer).where(Customer.store_id == store_id, Customer.is_active.is_(True)))
        .unique()
        .scalars()
    }
    if not customers:
        return []
    start_today, _ = business_day_range(today)
    with_next = set(
        db.execute(
            select(Reservation.customer_id).where(
                Reservation.store_id == store_id,
                Reservation.status == ReservationStatus.confirmed,
                Reservation.start_at >= start_today,
            )
        ).scalars()
    )
    visits = _visit_days(db, store_id)
    active_tickets = list(
        db.execute(
            select(CustomerTicket).where(
                CustomerTicket.customer_id.in_(customers.keys()), CustomerTicket.status == TicketStatus.active
            )
        )
        .unique()
        .scalars()
    )
    reserved = reserved_counts(db, [t.id for t in active_tickets])
    has_active = {t.customer_id for t in active_tickets}
    finished_rows = db.execute(
        select(CustomerTicket.customer_id, CustomerTicket.id, func.max(TicketUsage.used_at))
        .join(TicketUsage, TicketUsage.customer_ticket_id == CustomerTicket.id)
        .where(
            CustomerTicket.customer_id.in_(customers.keys()),
            CustomerTicket.status == TicketStatus.completed,
            CustomerTicket.total_count >= 2,
        )
        .group_by(CustomerTicket.customer_id, CustomerTicket.id)
    ).all()
    dismissed = {
        (d.customer_id, d.reason)
        for d in db.execute(
            select(FollowUpDismissal).where(
                FollowUpDismissal.customer_id.in_(customers.keys()), FollowUpDismissal.dismissed_until >= today
            )
        ).scalars()
    }

    found: dict[uuid.UUID, list[tuple[str, dict]]] = {}

    def add(customer_id: uuid.UUID, reason: str, detail: dict) -> None:
        if customer_id in with_next or (customer_id, reason) in dismissed:
            return
        found.setdefault(customer_id, []).append((reason, detail))

    for ticket in active_tickets:
        if ticket.expires_at and today <= ticket.expires_at <= today + timedelta(days=30):
            bookable = ticket.remaining_count - reserved.get(ticket.id, 0)
            if bookable > 0:
                add(
                    ticket.customer_id,
                    "ticket_expiring",
                    {
                        "plan": ticket.plan.name,
                        "remaining": bookable,
                        "days_left": (ticket.expires_at - today).days,
                        "expires_at": ticket.expires_at.isoformat(),
                    },
                )
    for customer_id, days in visits.items():
        if customer_id not in customers:
            continue
        since = (today - days[-1]).days
        if len(days) >= 3:
            gaps = [(b - a).days for a, b in zip(days, days[1:], strict=False)]
            avg = sum(gaps) / len(gaps)
            if since >= max(avg * 1.5, 21):
                add(customer_id, "interval_overdue", {"avg_interval": round(avg, 1), "days_since": since})
        elif len(days) == 1 and 7 <= since <= 30:
            add(customer_id, "new_no_return", {"days_since": since})
    for customer_id, _ticket_id, last_used in finished_rows:
        if customer_id in has_active or last_used is None:
            continue
        if (today - last_used.date()).days <= 60:
            add(customer_id, "ticket_finished", {"finished_days_ago": (today - last_used.date()).days})

    result: list[FollowUp] = []
    for customer_id, reasons in found.items():
        reasons.sort(key=lambda r: -REASONS[r[0]][1])
        customer = customers[customer_id]
        days = visits.get(customer_id, [])
        gaps = [(b - a).days for a, b in zip(days, days[1:], strict=False)]
        result.append(
            FollowUp(
                customer_id=customer_id,
                name=customer.name,
                name_kana=customer.name_kana,
                reason=reasons[0][0],
                reasons=[{"reason": r, "label": REASONS[r][0], **d} for r, d in reasons],
                last_visit=days[-1] if days else None,
                days_since=(today - days[-1]).days if days else None,
                visit_count=len(days),
                avg_interval=round(sum(gaps) / len(gaps), 1) if gaps else None,
                detail=reasons[0][1],
            )
        )
    result.sort(key=lambda f: (-f.priority, -(f.days_since or 0)))
    return result


def dismiss(db: Session, customer: Customer, reason: str, actor: User) -> None:
    if reason not in REASONS:
        from app.services.errors import ServiceError

        raise ServiceError("不明な理由です")
    db.add(
        FollowUpDismissal(
            customer_id=customer.id,
            reason=reason,
            dismissed_by=actor.id,
            dismissed_until=jst_today() + timedelta(days=DISMISS_DAYS),
        )
    )
    db.commit()
