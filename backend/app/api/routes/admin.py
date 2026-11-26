"""店舗・スタッフ・チケットプラン・事業者設定・操作ログ。参照はスタッフも可、変更は管理者だけ。"""

import io
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_admin, store_for
from app.core.security import hash_password, password_problem
from app.db.session import get_db
from app.models import AuditLog, BusinessSettings, Role, Store, TicketPlan, User
from app.schemas.hours import WeeklyHours
from app.schemas.staff import (
    AuditOut,
    BusinessSettingsIn,
    PlanIn,
    PlanOut,
    PlanUpdate,
    PreviewIn,
    ResetPasswordIn,
    StoreIn,
    StoreOut,
    StoreUpdate,
    UserIn,
    UserOut,
    UserUpdate,
)
from app.services import audit, business_settings, mail
from app.services.errors import ServiceError, not_found

router = APIRouter(tags=["admin"])


# ---------------------------------------------------------------- 店舗
def _store_values(data: dict) -> dict:
    if data.get("business_hours") is not None:
        data["business_hours"] = WeeklyHours.model_validate(data["business_hours"]).to_json()
    return data


@router.get("/stores", response_model=list[StoreOut])
def list_stores(
    include_inactive: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> list[Store]:
    stmt = select(Store).order_by(Store.created_at)
    if not include_inactive:
        stmt = stmt.where(Store.is_active.is_(True))
    if not user.is_admin:
        stmt = stmt.where(Store.id == user.store_id)
    return list(db.execute(stmt).scalars())


@router.post("/stores", response_model=StoreOut, status_code=status.HTTP_201_CREATED)
def create_store(payload: StoreIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)) -> Store:
    store = Store(**_store_values(payload.model_dump(mode="json")))
    db.add(store)
    db.flush()
    audit.record(db, admin, "store.created", "store", store.id, store_id=store.id, detail={"name": store.name})
    db.commit()
    return store


@router.get("/stores/{store_id}", response_model=StoreOut)
def get_store(store_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Store:
    return store_for(db, user, store_id)


@router.patch("/stores/{store_id}", response_model=StoreOut)
def update_store(
    store_id: uuid.UUID, payload: StoreUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)
) -> Store:
    store = store_for(db, admin, store_id)
    data = _store_values(payload.model_dump(mode="json", exclude_unset=True))
    for key, value in data.items():
        setattr(store, key, value)
    audit.record(db, admin, "store.updated", "store", store.id, store_id=store.id, detail={"fields": sorted(data)})
    db.commit()
    return store


# ---------------------------------------------------------------- スタッフ
def _check_role_store(db: Session, role: str, store_id: uuid.UUID | None) -> None:
    if role == Role.staff:
        if store_id is None:
            raise ServiceError("スタッフは所属店舗を選んでください")
        if db.get(Store, store_id) is None:
            raise not_found("店舗")
    elif store_id is not None:
        raise ServiceError("管理者は店舗に所属しません（全店舗を扱います）")


def _check_password(password: str, email: str) -> None:
    problem = password_problem(password, email=email)
    if problem:
        raise ServiceError(problem)


def _email_taken(db: Session, email: str, exclude: uuid.UUID | None = None) -> bool:
    stmt = select(User.id).where(User.email == email)
    if exclude:
        stmt = stmt.where(User.id != exclude)
    return db.execute(stmt).first() is not None


@router.get("/users", response_model=list[UserOut])
def list_users(
    store_id: uuid.UUID | None = None,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[User]:
    stmt = select(User).order_by(User.role, User.name)
    if not include_inactive:
        stmt = stmt.where(User.is_active.is_(True))
    if not user.is_admin:
        stmt = stmt.where(User.store_id == user.store_id)
    elif store_id is not None:
        stmt = stmt.where(User.store_id == store_id)
    return list(db.execute(stmt).unique().scalars())


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)) -> User:
    if _email_taken(db, payload.email):
        raise ServiceError("このメールアドレスはすでに登録されています", 409)
    _check_role_store(db, payload.role, payload.store_id)
    _check_password(payload.password, payload.email)
    user = User(
        name=payload.name,
        email=payload.email,
        role=payload.role,
        store_id=payload.store_id,
        web_bookable=payload.web_bookable,
        password_hash=hash_password(payload.password),
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        admin,
        "user.created",
        "user",
        user.id,
        store_id=user.store_id,
        detail={"name": user.name, "role": user.role},
    )
    db.commit()
    return user


def _user(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise not_found("スタッフ")
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID, payload: UserUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)
) -> User:
    user = _user(db, user_id)
    data = payload.model_dump(exclude_unset=True)
    if user.id == admin.id and (data.get("is_active") is False or data.get("role", user.role) != user.role):
        raise ServiceError("自分自身を無効にしたり、ロールを変えたりはできません")
    if data.get("email") and _email_taken(db, data["email"], user.id):
        raise ServiceError("このメールアドレスはすでに登録されています", 409)
    data = {k: v for k, v in data.items() if not (k in {"email", "name", "is_active", "web_bookable"} and v is None)}
    if "role" in data or "store_id" in data:
        role = data.get("role") or user.role
        store_id = data.get("store_id", user.store_id)
        if role == Role.admin:
            store_id = None
        _check_role_store(db, role, store_id)
        data["role"], data["store_id"] = role, store_id
    revoke = data.get("is_active") is False or ("role" in data and data["role"] != user.role)
    for key, value in data.items():
        setattr(user, key, value)
    if revoke:
        user.token_version += 1
    audit.record(db, admin, "user.updated", "user", user.id, store_id=user.store_id, detail={"fields": sorted(data)})
    db.commit()
    return user


@router.put("/users/{user_id}/weekly-shift", response_model=UserOut)
def update_shift(
    user_id: uuid.UUID, payload: WeeklyHours, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> User:
    target = _user(db, user_id)
    # 自分のシフトはスタッフ本人も変えられる。他人のシフトは管理者だけ
    if not user.is_admin and target.id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="管理者だけが操作できます")
    target.weekly_shift = payload.to_json()
    db.commit()
    return target


@router.post("/users/{user_id}/reset-password", response_model=UserOut)
def reset_password(
    user_id: uuid.UUID, payload: ResetPasswordIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)
) -> User:
    user = _user(db, user_id)
    _check_password(payload.new_password, user.email)
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = True
    user.token_version += 1
    if user.id != admin.id:
        user.totp_enabled, user.totp_secret_enc = False, None  # 端末をなくした管理者の復旧にも使う
    audit.record(db, admin, "user.password_reset", "user", user.id, store_id=user.store_id)
    db.commit()
    return user


# ---------------------------------------------------------------- チケットプラン
@router.get("/ticket-plans", response_model=list[PlanOut])
def list_plans(
    store_id: uuid.UUID | None = None,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[TicketPlan]:
    store = store_for(db, user, store_id)
    stmt = select(TicketPlan).where(TicketPlan.store_id == store.id).order_by(TicketPlan.total_count, TicketPlan.price)
    if not include_inactive:
        stmt = stmt.where(TicketPlan.is_active.is_(True))
    return list(db.execute(stmt).scalars())


@router.post("/ticket-plans", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(payload: PlanIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)) -> TicketPlan:
    store_for(db, admin, payload.store_id)
    plan = TicketPlan(**payload.model_dump())
    db.add(plan)
    db.flush()
    audit.record(
        db,
        admin,
        "ticket_plan.created",
        "ticket_plan",
        plan.id,
        store_id=plan.store_id,
        detail={"name": plan.name, "price": plan.price, "total_count": plan.total_count},
    )
    db.commit()
    return plan


@router.patch("/ticket-plans/{plan_id}", response_model=PlanOut)
def update_plan(
    plan_id: uuid.UUID, payload: PlanUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)
) -> TicketPlan:
    plan = db.get(TicketPlan, plan_id)
    if plan is None:
        raise not_found("チケットプラン")
    data = payload.model_dump(exclude_unset=True)
    nullable = {"valid_days"}
    data = {k: v for k, v in data.items() if v is not None or k in nullable}
    # 付与済みのチケットは購入時の値（回数・金額・期限）を持つので、プランを変えても影響しない
    for key, value in data.items():
        setattr(plan, key, value)
    audit.record(db, admin, "ticket_plan.updated", "ticket_plan", plan.id, store_id=plan.store_id, detail=data)
    db.commit()
    return plan


# ---------------------------------------------------------------- 事業者設定
SAMPLE_VALUES = {
    "store_name": "渋谷店",
    "datetime": "2026年12月4日(金) 10:00〜11:00",
    "ticket": "パーソナルトレーニング1回",
    "staff": "佐藤 美咲",
    "store_phone": "03-1234-5678",
    "code": "123456",
    "expires_minutes": "10",
    "app_url": "http://localhost:3100",
}
ICON_SIZE = 256


def _settings_out(row: BusinessSettings | None) -> dict:
    saved = (row.mail_templates if row else None) or {}
    templates = []
    for spec in business_settings.TEMPLATES.values():
        override = saved.get(spec.key) or {}
        custom = bool(override.get("subject") and override.get("body"))
        templates.append(
            {
                "key": spec.key,
                "label": spec.label,
                "subject": override["subject"] if custom else spec.subject,
                "body": override["body"] if custom else spec.body,
                "is_default": not custom,
                "default_subject": spec.subject,
                "default_body": spec.body,
                "placeholders": [{"name": k, "description": v} for k, v in spec.placeholders.items()],
            }
        )
    has_icon = bool(row and row.icon_data)
    return {
        "business_name": row.business_name if row else None,
        "effective_business_name": business_settings.business_name(row),
        "has_icon": has_icon,
        "icon_version": row.updated_at.strftime("%Y%m%d%H%M%S%f") if row and has_icon else None,
        "mail_from_name": row.mail_from_name if row else None,
        "mail_reply_to": row.mail_reply_to if row else None,
        "sender_address": mail.sender(None, encode=False),
        "templates": templates,
    }


@router.get("/business-settings")
def get_business_settings(db: Session = Depends(get_db), _: User = Depends(require_admin)) -> dict:
    return _settings_out(business_settings.get_settings_row(db))


@router.put("/business-settings")
def put_business_settings(
    payload: BusinessSettingsIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)
) -> dict:
    row = business_settings.get_or_create(db)
    templates = dict(row.mail_templates or {})
    for key, template in payload.mail_templates.items():
        if key not in business_settings.TEMPLATES:
            raise ServiceError("不明なメールの種類です")
        if template is None:
            templates.pop(key, None)
            continue
        business_settings.validate_template(key, template.subject, template.body)
        templates[key] = {"subject": template.subject, "body": template.body}
    row.business_name = payload.business_name or None
    row.mail_from_name = payload.mail_from_name or None
    row.mail_reply_to = str(payload.mail_reply_to) if payload.mail_reply_to else None
    row.mail_templates = templates or None
    audit.record(db, admin, "business_settings.updated", "business_settings", "1")
    db.commit()
    return _settings_out(row)


@router.put("/business-settings/icon")
async def put_icon(
    file: UploadFile = File(), db: Session = Depends(get_db), admin: User = Depends(require_admin)
) -> dict:
    data = await file.read(business_settings.ICON_MAX_BYTES + 1)
    if len(data) > business_settings.ICON_MAX_BYTES:
        raise ServiceError(f"アイコンは {business_settings.ICON_MAX_BYTES // 1024}KB 以下にしてください")
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {"PNG", "JPEG", "WEBP"}:
                raise ServiceError("アイコンは PNG・JPEG・WebP の画像にしてください")
            if image.width * image.height > 4096 * 4096:
                raise ServiceError("画像が大きすぎます")
            image.thumbnail((ICON_SIZE, ICON_SIZE))
            # 読み込んだ画素だけで PNG に描き直す（メタデータや細工されたデータを持ち込まない）
            clean = Image.new("RGBA", image.size)
            clean.paste(image.convert("RGBA"))
            out = io.BytesIO()
            clean.save(out, format="PNG", optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ServiceError("画像を読み込めませんでした") from exc
    row = business_settings.get_or_create(db)
    row.icon_data, row.icon_content_type = out.getvalue(), "image/png"
    row.updated_at = datetime.now().astimezone()
    audit.record(db, admin, "business_settings.icon_updated", "business_settings", "1")
    db.commit()
    return _settings_out(row)


@router.delete("/business-settings/icon")
def delete_icon(db: Session = Depends(get_db), admin: User = Depends(require_admin)) -> dict:
    row = business_settings.get_or_create(db)
    row.icon_data = row.icon_content_type = None
    audit.record(db, admin, "business_settings.icon_deleted", "business_settings", "1")
    db.commit()
    return _settings_out(row)


@router.post("/business-settings/preview")
def preview(payload: PreviewIn, db: Session = Depends(get_db), _: User = Depends(require_admin)) -> dict:
    business_settings.validate_template(payload.kind, payload.subject, payload.body)
    current = business_settings.get_settings_row(db)
    sample = BusinessSettings(
        id=1,
        business_name=current.business_name if current else None,
        mail_templates={payload.kind: {"subject": payload.subject, "body": payload.body}},
    )
    subject, body = business_settings.render(sample, payload.kind, SAMPLE_VALUES)
    return {"subject": subject, "body": body}


# ---------------------------------------------------------------- 操作ログ
@router.get("/audit-logs", response_model=list[AuditOut])
def audit_logs(
    store_id: uuid.UUID | None = None,
    action: str | None = Query(default=None, max_length=60),
    before: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if store_id:
        stmt = stmt.where(AuditLog.store_id == store_id)
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action))
    if before:
        stmt = stmt.where(AuditLog.created_at < before)
    return list(db.execute(stmt).scalars())
