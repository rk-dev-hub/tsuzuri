"""顧客向け予約アプリ（BFF）が呼ぶ API。旧契約（パス・入出力の形）を引き継ぐ。

- 使えるのは、顧客として登録されている店舗（Web 予約 ON）だけ。それ以外は存在の有無を区別せず 404。
- 予約できない理由（休日・埋まり・時間外）は区別させず、空き枠の開始時刻だけを返す。
- コード発行は登録の有無にかかわらず常に 202。検証の失敗理由も区別しない。
"""

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_customer
from app.core import rate_limit
from app.core.config import get_settings
from app.core.security import create_token
from app.core.timezone import now_jst
from app.db.session import get_db
from app.models import (
    CustomerAccount,
    CustomerTicket,
    Reservation,
    Store,
    TicketPlan,
    TicketStatus,
    User,
)
from app.schemas.customer import (
    AvailabilityDaysOut,
    AvailabilityOut,
    AvailabilityRangeOut,
    BrandingOut,
    CustomerAccountOut,
    CustomerReservationCreate,
    CustomerReservationOut,
    CustomerTicketOut,
    CustomerToken,
    DayAvailabilityOut,
    DaySlotsOut,
    LoginCodeRequest,
    LoginCodeVerify,
    StoreDetailOut,
    StoreStaffOut,
    StoreSummaryOut,
)
from app.schemas.hours import booking_settings_of
from app.services import availability, business_settings, customer_auth, customer_booking, customer_link, tickets
from app.services.booking_rules import reserved_counts

router = APIRouter(prefix="/customer", tags=["customer"])
NOT_FOUND = "指定された内容は見つかりません"
RANGE_MAX_DAYS = 14


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)


# ---------------------------------------------------------------- 公開
@router.get("/branding", response_model=BrandingOut)
def branding(db: Session = Depends(get_db)) -> BrandingOut:
    row = business_settings.get_settings_row(db)
    has_icon = bool(row and row.icon_data)
    return BrandingOut(
        business_name=business_settings.business_name(row),
        has_icon=has_icon,
        icon_version=row.updated_at.strftime("%Y%m%d%H%M%S%f") if row and has_icon else None,
    )


@router.get("/branding/icon")
def branding_icon(db: Session = Depends(get_db)) -> Response:
    row = business_settings.get_settings_row(db)
    if row is None or not row.icon_data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="アイコンがありません")
    return Response(
        content=row.icon_data,
        media_type=row.icon_content_type or "image/png",
        headers={"Cache-Control": "public, max-age=300"},
    )


# ---------------------------------------------------------------- 認証
@router.post("/auth/request-code", status_code=status.HTTP_202_ACCEPTED)
def request_code(payload: LoginCodeRequest, request: Request, db: Session = Depends(get_db)) -> dict[str, str]:
    if rate_limit.customer_code_ip_limiter.hit(client_ip(request)):
        customer_auth.request_login_code(db, payload.email, app_url=get_settings().booking_app_url)
    return {"status": "accepted"}


@router.post("/auth/verify", response_model=CustomerToken)
def verify_code(payload: LoginCodeVerify, db: Session = Depends(get_db)) -> CustomerToken:
    account = customer_auth.verify_login_code(db, payload.email, payload.code)
    if account is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, detail="コードが正しくないか、有効期限が切れています。もう一度お試しください"
        )
    return CustomerToken(
        access_token=create_token(
            account.id, "customer", expires=timedelta(days=get_settings().customer_token_expire_days)
        )
    )


# ---------------------------------------------------------------- アカウント
@router.get("/me", response_model=CustomerAccountOut)
def me(account: CustomerAccount = Depends(current_customer)) -> CustomerAccount:
    return account


@router.put("/me", status_code=status.HTTP_405_METHOD_NOT_ALLOWED)
def update_me(_: CustomerAccount = Depends(current_customer)) -> None:
    raise HTTPException(status.HTTP_405_METHOD_NOT_ALLOWED, detail="お客様情報の変更は店舗にお問い合わせください")


# ---------------------------------------------------------------- 店舗・空き枠
def my_store(
    store_id: uuid.UUID, db: Session = Depends(get_db), account: CustomerAccount = Depends(current_customer)
) -> Store:
    if customer_link.my_customer_for_store(db, account, store_id) is None:
        raise _not_found()
    store = db.get(Store, store_id)
    if store is None:
        raise _not_found()
    return store


def _plan(db: Session, store: Store, plan_id: uuid.UUID) -> TicketPlan:
    plan = db.get(TicketPlan, plan_id)
    if plan is None or plan.store_id != store.id or not plan.is_active or not plan.web_bookable:
        raise _not_found()
    return plan


def _staff(db: Session, store: Store, staff_id: uuid.UUID | None) -> User | None:
    if staff_id is None:
        return None
    staff = db.get(User, staff_id)
    if staff is None or staff.store_id != store.id or not staff.is_active or not staff.web_bookable:
        raise _not_found()
    return staff


@router.get("/stores", response_model=list[StoreSummaryOut])
def my_stores(db: Session = Depends(get_db), account: CustomerAccount = Depends(current_customer)) -> list[Store]:
    stores = (db.get(Store, customer.store_id) for customer in customer_link.my_customers(db, account))
    return [store for store in stores if store is not None]


@router.get("/stores/{store_id}", response_model=StoreDetailOut)
def store_detail(store: Store = Depends(my_store)) -> StoreDetailOut:
    return StoreDetailOut(
        id=store.id,
        name=store.name,
        address=store.address,
        phone=store.phone,
        business_hours=store.business_hours,
        booking_settings=booking_settings_of(store.booking_settings),
    )


@router.get("/stores/{store_id}/staff", response_model=list[StoreStaffOut])
def store_staff(store: Store = Depends(my_store), db: Session = Depends(get_db)) -> list[User]:
    return availability.candidate_staff(db, store)


@router.get("/stores/{store_id}/availability", response_model=AvailabilityOut)
def store_availability(
    target_date: date = Query(alias="date"),
    ticket_plan_id: uuid.UUID = Query(),
    staff_id: uuid.UUID | None = None,
    store: Store = Depends(my_store),
    db: Session = Depends(get_db),
) -> AvailabilityOut:
    plan = _plan(db, store, ticket_plan_id)
    slots = availability.list_available_slots(
        db,
        store=store,
        target_date=target_date,
        duration_minutes=plan.duration_minutes,
        staff=_staff(db, store, staff_id),
        now=now_jst(),
    )
    return AvailabilityOut(date=target_date, slots=slots)


@router.get("/stores/{store_id}/availability/days", response_model=AvailabilityDaysOut)
def store_availability_days(
    date_from: date = Query(alias="from"),
    date_to: date = Query(alias="to"),
    ticket_plan_id: uuid.UUID = Query(),
    staff_id: uuid.UUID | None = None,
    store: Store = Depends(my_store),
    db: Session = Depends(get_db),
) -> AvailabilityDaysOut:
    plan = _plan(db, store, ticket_plan_id)
    staff = _staff(db, store, staff_id)
    limit = booking_settings_of(store.booking_settings).max_advance_days
    if date_to < date_from or (date_to - date_from).days > limit:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"期間は{limit}日以内で指定してください")
    days = availability.list_available_days(
        db,
        store=store,
        date_from=date_from,
        date_to=date_to,
        duration_minutes=plan.duration_minutes,
        staff=staff,
        now=now_jst(),
    )
    return AvailabilityDaysOut(days=[DayAvailabilityOut(date=d.date, available=d.available) for d in days])


@router.get("/stores/{store_id}/availability/range", response_model=AvailabilityRangeOut)
def store_availability_range(
    date_from: date = Query(alias="from"),
    date_to: date = Query(alias="to"),
    ticket_plan_id: uuid.UUID = Query(),
    staff_id: uuid.UUID | None = None,
    store: Store = Depends(my_store),
    db: Session = Depends(get_db),
) -> AvailabilityRangeOut:
    plan = _plan(db, store, ticket_plan_id)
    staff = _staff(db, store, staff_id)
    if date_to < date_from or (date_to - date_from).days >= RANGE_MAX_DAYS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"期間は{RANGE_MAX_DAYS}日以内で指定してください"
        )
    days = availability.list_slots_range(
        db,
        store=store,
        date_from=date_from,
        date_to=date_to,
        duration_minutes=plan.duration_minutes,
        staff=staff,
        now=now_jst(),
    )
    return AvailabilityRangeOut(days=[DaySlotsOut(date=d.date, slots=d.slots) for d in days])


# ---------------------------------------------------------------- チケット・予約
@router.get("/tickets", response_model=list[CustomerTicketOut])
def my_tickets(
    store_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    account: CustomerAccount = Depends(current_customer),
) -> list[CustomerTicketOut]:
    customers = [c for c in customer_link.my_customers(db, account) if store_id is None or c.store_id == store_id]
    if not customers:
        return []
    for customer in customers:
        tickets.expire_overdue(db, customer_id=customer.id)
    db.commit()
    rows = (
        db.execute(
            select(CustomerTicket, TicketPlan, Store)
            .join(TicketPlan, TicketPlan.id == CustomerTicket.ticket_plan_id)
            .join(Store, Store.id == TicketPlan.store_id)
            .where(
                CustomerTicket.customer_id.in_([c.id for c in customers]),
                CustomerTicket.status == TicketStatus.active,
                TicketPlan.is_active.is_(True),
                TicketPlan.web_bookable.is_(True),
            )
            .order_by(CustomerTicket.expires_at.asc().nulls_last())
        )
        .unique()
        .all()
    )
    reserved = reserved_counts(db, [ticket.id for ticket, _, _ in rows])
    return [
        CustomerTicketOut(
            id=ticket.id,
            store_id=store.id,
            store_name=store.name,
            ticket_plan_id=plan.id,
            plan_name=plan.name,
            duration_minutes=plan.duration_minutes,
            total_count=ticket.total_count,
            remaining_count=ticket.remaining_count,
            bookable_count=max(ticket.remaining_count - reserved.get(ticket.id, 0), 0),
            expires_at=ticket.expires_at,
        )
        for ticket, plan, store in rows
    ]


def _view(db: Session, reservation: Reservation) -> CustomerReservationOut:
    store = db.get(Store, reservation.store_id)
    return CustomerReservationOut(
        id=reservation.id,
        store_id=reservation.store_id,
        store_name=store.name if store else "",
        store_phone=store.phone if store else None,
        start_at=reservation.start_at,
        end_at=reservation.end_at,
        status=str(reservation.status),
        ticket_plan_name=reservation.ticket.plan.name if reservation.ticket else None,
        staff_name=reservation.staff.name if reservation.staff else None,
        cancellable=store is not None and customer_booking.can_cancel(db, reservation, store, now_jst()),
    )


@router.get("/reservations", response_model=list[CustomerReservationOut])
def my_reservations(
    db: Session = Depends(get_db), account: CustomerAccount = Depends(current_customer)
) -> list[CustomerReservationOut]:
    customer_ids = [c.id for c in customer_link.my_customers(db, account)]
    conditions = [Reservation.customer_account_id == account.id]
    if customer_ids:
        conditions.append(Reservation.customer_id.in_(customer_ids))
    rows = db.execute(select(Reservation).where(or_(*conditions)).order_by(Reservation.start_at.desc()).limit(200))
    return [_view(db, r) for r in rows.unique().scalars()]


@router.post("/reservations", response_model=CustomerReservationOut, status_code=status.HTTP_201_CREATED)
def book(
    payload: CustomerReservationCreate,
    db: Session = Depends(get_db),
    account: CustomerAccount = Depends(current_customer),
) -> CustomerReservationOut:
    store = db.get(Store, payload.store_id)
    if store is None or not store.is_active or not store.web_booking_enabled:
        raise _not_found()
    reservation = customer_booking.create_reservation(
        db,
        account=account,
        store=store,
        plan=_plan(db, store, payload.ticket_plan_id),
        staff=_staff(db, store, payload.staff_id),
        start_at=payload.start_at,
        notes=(payload.notes or "").strip() or None,
        now=now_jst(),
    )
    return _view(db, reservation)


@router.post("/reservations/{reservation_id}/cancel", response_model=CustomerReservationOut)
def cancel(
    reservation_id: uuid.UUID, db: Session = Depends(get_db), account: CustomerAccount = Depends(current_customer)
) -> CustomerReservationOut:
    reservation = customer_booking.cancel_reservation(db, account=account, reservation_id=reservation_id, now=now_jst())
    return _view(db, reservation)
