"""顧客・メモ・チケット・時系列。"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, ensure_store_access, store_for
from app.db.session import get_db
from app.models import Customer, CustomerNote, TicketPlan, User
from app.schemas.staff import (
    CustomerIn,
    CustomerListOut,
    CustomerOut,
    CustomerTicketOut,
    CustomerUpdate,
    GrantIn,
    NoteIn,
    NoteOut,
    TimelineEvent,
)
from app.services import customers, tickets
from app.services.errors import ServiceError, not_found

router = APIRouter(prefix="/customers", tags=["customers"])


def load_customer(db: Session, user: User, customer_id: uuid.UUID) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise not_found("顧客")
    ensure_store_access(user, customer.store_id)
    return customer


def _out(db: Session, customer: Customer) -> CustomerOut:
    return CustomerOut.model_validate(customer).model_copy(update=customers.detail_stats(db, customer))


@router.get("", response_model=CustomerListOut)
def list_customers(
    store_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, max_length=100),
    sort: str = Query(default="recent", pattern="^(recent|name|created|next)$"),
    page: int = Query(default=1, ge=1, le=1000),
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> CustomerListOut:
    store = store_for(db, user, store_id)
    items, total = customers.list_customers(db, store.id, q=q, sort=sort, page=page, include_inactive=include_inactive)
    return CustomerListOut.model_validate(
        {"items": items, "total": total, "page": page, "page_size": customers.PAGE_SIZE}
    )


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerIn, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> CustomerOut:
    store = store_for(db, user, payload.store_id)
    data = payload.model_dump(exclude={"store_id"})
    customer = Customer(
        store_id=store.id, **{k: (v.strip() if isinstance(v, str) else v) or None for k, v in data.items()}
    )
    customer.name = payload.name.strip()
    db.add(customer)
    db.commit()
    return _out(db, customer)


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(
    customer_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> CustomerOut:
    return _out(db, load_customer(db, user, customer_id))


@router.patch("/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: uuid.UUID, payload: CustomerUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> CustomerOut:
    customer = load_customer(db, user, customer_id)
    data = payload.model_dump(exclude_unset=True, exclude={"store_id"})
    if data.get("name", "x") is None or data.get("is_active", True) is None:
        raise ServiceError("名前は空にできません")
    if "email" in data and (data["email"] or None) != customer.email and customer.customer_account_id:
        customer.customer_account_id = (
            None  # メールアドレスが変わったら予約アプリとの紐付けを外す（次回ログインで付け直す）
        )
    for key, value in data.items():
        setattr(customer, key, (value.strip() or None) if isinstance(value, str) else value)
    db.commit()
    return _out(db, customer)


@router.get("/{customer_id}/timeline", response_model=list[TimelineEvent])
def get_timeline(
    customer_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> list[dict]:
    return customers.timeline(db, load_customer(db, user, customer_id))


def _note_out(note: CustomerNote) -> NoteOut:
    return NoteOut(
        id=note.id,
        kind=note.kind,
        content=note.content,
        created_at=note.created_at,
        author_id=note.author_id,
        author_name=note.author.name,
    )


@router.get("/{customer_id}/notes", response_model=list[NoteOut])
def list_notes(
    customer_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> list[NoteOut]:
    customer = load_customer(db, user, customer_id)
    rows = (
        db.execute(
            select(CustomerNote).where(CustomerNote.customer_id == customer.id).order_by(CustomerNote.created_at.desc())
        )
        .unique()
        .scalars()
    )
    return [_note_out(n) for n in rows]


@router.post("/{customer_id}/notes", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def add_note(
    customer_id: uuid.UUID, payload: NoteIn, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> NoteOut:
    customer = load_customer(db, user, customer_id)
    note = CustomerNote(customer_id=customer.id, author_id=user.id, kind=payload.kind, content=payload.content.strip())
    db.add(note)
    db.commit()
    db.refresh(note)
    return _note_out(note)


@router.delete("/{customer_id}/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(
    customer_id: uuid.UUID, note_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> None:
    customer = load_customer(db, user, customer_id)
    note = db.get(CustomerNote, note_id)
    if note is None or note.customer_id != customer.id:
        raise not_found("メモ")
    if note.author_id != user.id and not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="書いた本人か管理者だけが削除できます")
    db.delete(note)
    db.commit()


@router.get("/{customer_id}/tickets", response_model=list[CustomerTicketOut])
def list_tickets(
    customer_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> list[dict]:
    customer = load_customer(db, user, customer_id)
    tickets.expire_overdue(db, customer_id=customer.id)
    db.commit()
    return customers.ticket_rows(db, customer)


@router.post("/{customer_id}/tickets", response_model=list[CustomerTicketOut], status_code=status.HTTP_201_CREATED)
def grant_ticket(
    customer_id: uuid.UUID, payload: GrantIn, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> list[dict]:
    customer = load_customer(db, user, customer_id)
    plan = db.get(TicketPlan, payload.ticket_plan_id)
    if plan is None:
        raise not_found("チケットプラン")
    tickets.grant(db, customer, plan, user)
    db.commit()
    return customers.ticket_rows(db, customer)
