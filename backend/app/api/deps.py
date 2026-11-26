"""認証・認可の依存関係。"""

import ipaddress
import uuid
from datetime import timedelta

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.config import get_settings
from app.core.security import csrf_matches, decode_token
from app.db.session import get_db
from app.models import CustomerAccount, Store, User

SESSION_COOKIE = "tsuzuri_session"
CSRF_COOKIE = "tsuzuri_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _unauthorized(message: str = "ログインしてください") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=message)


def verify_csrf(request: Request) -> None:
    """状態を変えるリクエストはダブルサブミット CSRF トークンを確認する（Cookie 認証のため）。"""
    if request.method in SAFE_METHODS:
        return
    if not csrf_matches(request.cookies.get(CSRF_COOKIE), request.headers.get(CSRF_HEADER)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="画面を再読み込みしてからやり直してください")


def _user_from_session(db: Session, token: str | None) -> User:
    if not token:
        raise _unauthorized()
    payload = decode_token(token, "staff")
    if payload is None:
        raise _unauthorized("ログインの有効期限が切れました。もう一度ログインしてください")
    try:
        user = db.get(User, uuid.UUID(payload["sub"]))
    except ValueError:
        raise _unauthorized() from None
    if user is None or not user.is_active or user.token_version != payload.get("ver"):
        raise _unauthorized("ログインの有効期限が切れました。もう一度ログインしてください")
    return user


def current_user_allow_password_change(
    request: Request,
    db: Session = Depends(get_db),
    session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> User:
    """初回パスワード変更が済んでいなくても使える（パスワード変更・自分の情報・ログアウト用）。"""
    verify_csrf(request)
    return _user_from_session(db, session)


def current_user(user: User = Depends(current_user_allow_password_change)) -> User:
    if user.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="最初にパスワードを変更してください")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="管理者だけが操作できます")
    return user


def store_for(db: Session, user: User, store_id: uuid.UUID | None) -> Store:
    """操作対象の店舗。スタッフは自店舗だけ（他店舗は存在しないものとして 404）。"""
    if not user.is_admin:
        if store_id is not None and store_id != user.store_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="店舗が見つかりません")
        store_id = user.store_id
    if store_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="店舗を指定してください")
    store = db.get(Store, store_id)
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="店舗が見つかりません")
    return store


def ensure_store_access(user: User, store_id: uuid.UUID) -> None:
    if not user.is_admin and user.store_id != store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="見つかりません")


def client_ip(request: Request) -> str:
    """接続元 IP。信頼できるプロキシ（顧客アプリの BFF）からのときだけ X-Forwarded-For を使う。"""
    peer = request.client.host if request.client else "unknown"
    trusted = [item.strip() for item in get_settings().trusted_proxy_ips.split(",") if item.strip()]
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded and trusted:
        try:
            address = ipaddress.ip_address(peer)
            if any(address in ipaddress.ip_network(net, strict=False) for net in trusted):
                return forwarded.split(",")[-1].strip()
        except ValueError:
            pass
    return peer


def current_customer(
    db: Session = Depends(get_db), authorization: str | None = Header(default=None)
) -> CustomerAccount:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _unauthorized()
    payload = decode_token(authorization[7:].strip(), "customer")
    if payload is None:
        raise _unauthorized()
    try:
        account = db.get(CustomerAccount, uuid.UUID(payload["sub"]))
    except ValueError:
        raise _unauthorized() from None
    if account is None or not account.is_active:
        raise _unauthorized()
    if not rate_limit.customer_api_limiter.hit(str(account.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail="しばらく時間をおいてからお試しください")
    return account


def session_lifetime() -> timedelta:
    return timedelta(hours=get_settings().staff_session_hours)
