"""Tsuzuri（AI アシスタント）の API。どれも読み取りと下書きだけで、DB の業務データは書き換えない。"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.ai import tasks
from app.api.deps import current_user, store_for
from app.api.routes.customers import load_customer
from app.api.routes.operations import _check_period, load_reservation
from app.core.config import get_settings
from app.db.session import get_db
from app.models import User
from app.schemas.staff import FollowUpMessageIn, NoteDraftIn, ReportCommentIn
from app.services import follow_up, reports
from app.services.errors import ServiceError

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status")
def status(_: User = Depends(current_user)) -> dict:
    settings = get_settings()
    return {"enabled": settings.ai_enabled, "model": settings.tsuzuri_ai_model if settings.ai_enabled else None}


@router.get("/briefings/{reservation_id}")
def briefing(
    reservation_id: uuid.UUID, refresh: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> dict:
    return tasks.briefing(db, load_reservation(db, user, reservation_id), user, refresh=refresh)


@router.post("/note-draft")
def note_draft(payload: NoteDraftIn, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    customer = load_customer(db, user, payload.customer_id)
    return tasks.note_draft(db, user, customer, payload.text, payload.kind_hint)


@router.post("/follow-up-message")
def follow_up_message(
    payload: FollowUpMessageIn, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> dict:
    customer = load_customer(db, user, payload.customer_id)
    if payload.reason not in follow_up.REASONS:
        raise ServiceError("不明な理由です")
    # 理由の詳細はコードが判定したものを使う（画面から渡された値は使わない）
    match = next((f for f in follow_up.find(db, customer.store_id) if f.customer_id == customer.id), None)
    detail = {}
    if match:
        detail = next((r for r in match.reasons if r["reason"] == payload.reason), match.detail)
        detail = {k: v for k, v in detail.items() if k not in {"reason", "label"}}
    return tasks.follow_up_message(db, user, customer, payload.reason, detail, payload.tone)


@router.post("/report-comment")
def report_comment(payload: ReportCommentIn, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    store = store_for(db, user, payload.store_id)
    _check_period(payload.date_from, payload.date_to)
    report = reports.sales_report(db, store.id, payload.date_from, payload.date_to)
    return tasks.report_comment(db, user, report)
