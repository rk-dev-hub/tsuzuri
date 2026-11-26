"""スタッフのログイン・二段階認証・パスワード変更。"""

import uuid
from datetime import timedelta

import pyotp
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    client_ip,
    current_user,
    current_user_allow_password_change,
    session_lifetime,
    verify_csrf,
)
from app.core import rate_limit
from app.core.config import get_settings
from app.core.security import (
    create_token,
    decode_token,
    decrypt,
    encrypt,
    hash_password,
    needs_rehash,
    new_csrf_token,
    password_problem,
    verify_password,
)
from app.core.timezone import now_jst
from app.db.session import get_db
from app.models import User
from app.schemas.staff import ChangePasswordIn, LoginIn, LoginOut, MeOut, MfaIn, PasswordConfirmIn, TotpEnableIn
from app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])
MFA_COOKIE = "tsuzuri_mfa"
LOGIN_FAILED = "メールアドレスまたはパスワードが正しくありません"
LOCKED = "ログインの失敗が続いたため、しばらくログインできません。15 分ほどおいてからお試しください"


def _set_cookie(response: Response, name: str, value: str, max_age: int, *, http_only: bool = True) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=http_only,
        secure=get_settings().cookie_secure,
        samesite="lax",
        path="/",
    )


def _start_session(response: Response, db: Session, user: User) -> MeOut:
    lifetime = int(session_lifetime().total_seconds())
    token = create_token(user.id, "staff", expires=session_lifetime(), version=user.token_version)
    _set_cookie(response, SESSION_COOKIE, token, lifetime)
    _set_cookie(response, CSRF_COOKIE, new_csrf_token(), lifetime, http_only=False)
    response.delete_cookie(MFA_COOKIE, path="/")
    user.last_login_at = now_jst()
    audit.record(db, user, "auth.login", "user", user.id, store_id=user.store_id)
    db.commit()
    return MeOut.model_validate(user)


@router.get("/csrf")
def csrf(response: Response, tsuzuri_csrf: str | None = Cookie(default=None)) -> dict[str, bool]:
    """ログイン前にも CSRF Cookie を配る（ログインフォームの送信に使う）。"""
    if not tsuzuri_csrf:
        _set_cookie(response, CSRF_COOKIE, new_csrf_token(), 12 * 3600, http_only=False)
    return {"ok": True}


@router.post("/login", response_model=LoginOut)
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> LoginOut:
    verify_csrf(request)
    email_key = f"email:{payload.email.lower()}"
    ip_key = f"ip:{client_ip(request)}"
    if rate_limit.login_failures.is_blocked(email_key) or rate_limit.login_failures.is_blocked(ip_key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=LOCKED)
    user = db.execute(select(User).where(User.email == payload.email)).unique().scalars().first()
    ok = verify_password(payload.password, user.password_hash if user else None)
    if not ok or user is None or not user.is_active:
        rate_limit.login_failures.record(email_key)
        rate_limit.login_failures.record(ip_key)
        if user is not None:
            audit.record(
                db, None, "auth.login_failed", "user", user.id, store_id=user.store_id, actor_label="（ログイン失敗）"
            )
            db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=LOGIN_FAILED)
    rate_limit.login_failures.reset(email_key)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    if user.totp_enabled:
        pending = create_token(user.id, "mfa", expires=timedelta(minutes=5), version=user.token_version)
        _set_cookie(response, MFA_COOKIE, pending, 300)
        db.commit()
        return LoginOut(mfa_required=True)
    return LoginOut(user=_start_session(response, db, user))


@router.post("/mfa", response_model=LoginOut)
def mfa(
    payload: MfaIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    tsuzuri_mfa: str | None = Cookie(default=None),
) -> LoginOut:
    verify_csrf(request)
    claims = decode_token(tsuzuri_mfa or "", "mfa")
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="もう一度ログインしてください")
    key = f"mfa:{claims['sub']}"
    if rate_limit.mfa_failures.is_blocked(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=LOCKED)
    user = db.get(User, uuid.UUID(claims["sub"]))
    secret = decrypt(user.totp_secret_enc) if user and user.totp_secret_enc else None
    if user is None or not user.is_active or user.token_version != claims.get("ver") or secret is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="もう一度ログインしてください")
    if not pyotp.TOTP(secret).verify(payload.code, valid_window=1):
        rate_limit.mfa_failures.record(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="確認コードが正しくありません")
    rate_limit.mfa_failures.reset(key)
    return LoginOut(user=_start_session(response, db, user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    tsuzuri_session: str | None = Cookie(default=None),
) -> Response:
    verify_csrf(request)
    claims = decode_token(tsuzuri_session or "", "staff")
    if claims:
        user = db.get(User, uuid.UUID(claims["sub"]))
        if user and user.token_version == claims.get("ver"):
            user.token_version += 1  # 発行済みのセッションをすべて無効にする
            db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user_allow_password_change)) -> User:
    return user


@router.post("/change-password", response_model=MeOut)
def change_password(
    payload: ChangePasswordIn,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(current_user_allow_password_change),
) -> MeOut:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="現在のパスワードが正しくありません")
    if payload.new_password == payload.current_password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="今と違うパスワードにしてください")
    problem = password_problem(payload.new_password, email=user.email)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=problem)
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    user.token_version += 1
    audit.record(db, user, "auth.password_changed", "user", user.id, store_id=user.store_id)
    db.commit()
    return _start_session(response, db, user)  # ほかの端末のセッションは無効にし、この端末は続けて使える


def _require_admin_self(user: User) -> None:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="二段階認証は管理者だけが設定できます")


@router.post("/totp/setup")
def totp_setup(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, str]:
    _require_admin_self(user)
    if user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="二段階認証はすでに有効です")
    secret = pyotp.random_base32()
    user.totp_secret_enc = encrypt(secret)
    db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="Tsuzuri")
    return {"secret": secret, "otpauth_uri": uri}


@router.post("/totp/enable", response_model=MeOut)
def totp_enable(payload: TotpEnableIn, db: Session = Depends(get_db), user: User = Depends(current_user)) -> User:
    _require_admin_self(user)
    secret = decrypt(user.totp_secret_enc) if user.totp_secret_enc else None
    if secret is None or not pyotp.TOTP(secret).verify(payload.code, valid_window=1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="確認コードが正しくありません")
    user.totp_enabled = True
    audit.record(db, user, "auth.totp_enabled", "user", user.id)
    db.commit()
    return user


@router.post("/totp/disable", response_model=MeOut)
def totp_disable(payload: PasswordConfirmIn, db: Session = Depends(get_db), user: User = Depends(current_user)) -> User:
    _require_admin_self(user)
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="パスワードが正しくありません")
    user.totp_enabled = False
    user.totp_secret_enc = None
    audit.record(db, user, "auth.totp_disabled", "user", user.id)
    db.commit()
    return user
