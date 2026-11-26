"""パスワード・トークン・CSRF・暗号化の共通処理。"""

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import DUMMY_SECRET_KEYS, get_settings

ALGORITHM = "HS256"
MIN_PASSWORD_LENGTH = 12
TokenType = Literal["staff", "mfa", "customer"]

_hasher = PasswordHasher()  # Argon2id（ライブラリ既定のパラメータは OWASP の推奨値以上）
# 存在しないユーザーでも同じだけ時間をかけ、ユーザーの有無を応答時間から推測させないためのダミー
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


class SecretKeyError(RuntimeError):
    pass


@lru_cache
def secret_key() -> str:
    """署名・暗号化の鍵。環境変数がダミーなら、起動スクリプトが生成したファイルを読む。"""
    settings = get_settings()
    key = settings.secret_key.strip()
    if key in DUMMY_SECRET_KEYS:
        path = settings.secret_key_file
        if path.exists():
            key = path.read_text().strip()
        elif settings.is_production:
            raise SecretKeyError("SECRET_KEY が未設定です")
        else:
            # 開発・テストでファイルも無い場合だけ、プロセス内の一時的な鍵を使う（再起動でログアウトされる）
            key = secrets.token_urlsafe(48)
    if len(key) < 32:
        raise SecretKeyError("SECRET_KEY は 32 文字以上にしてください")
    return key


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problem(password: str, *, email: str | None = None) -> str | None:
    """新しいパスワードの検査。問題がなければ None。"""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"パスワードは{MIN_PASSWORD_LENGTH}文字以上にしてください"
    if len(password) > 128:
        return "パスワードは128文字以内にしてください"
    if password.strip() != password:
        return "パスワードの前後に空白は使えません"
    if len(set(password)) < 5:
        return "同じ文字の繰り返しが多すぎます"
    if email and email.split("@")[0].lower() in password.lower() and len(email.split("@")[0]) >= 4:
        return "メールアドレスを含むパスワードは使えません"
    return None


def create_token(
    subject: uuid.UUID, typ: TokenType, *, expires: timedelta, version: int = 0, extra: dict | None = None
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "typ": typ,
        "ver": version,
        "iat": now,
        "exp": now + expires,
        "jti": secrets.token_urlsafe(8),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, secret_key(), algorithm=ALGORITHM)


def decode_token(token: str, typ: TokenType) -> dict[str, Any] | None:
    try:
        payload = jwt.decode(token, secret_key(), algorithms=[ALGORITHM], options={"require": ["exp", "sub", "typ"]})
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != typ:
        return None
    return payload


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_matches(cookie_value: str | None, header_value: str | None) -> bool:
    if not cookie_value or not header_value:
        return False
    return hmac.compare_digest(cookie_value, header_value)


def keyed_hash(value: str, purpose: str) -> str:
    """ワンタイムコードなど短い値のハッシュ（秘密鍵付き HMAC）。DB が漏れても総当たりで戻せないようにする。"""
    key = hashlib.sha256(f"{purpose}:{secret_key()}".encode()).digest()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def _fernet() -> Fernet:
    digest = hashlib.sha256(f"fernet:{secret_key()}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str | None:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None
