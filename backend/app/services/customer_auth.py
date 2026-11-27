"""顧客向け予約アプリのログイン（メールアドレス宛のワンタイムコード）。

顧客にパスワードを持たせない代わりに、6桁のコードをメールで送って本人確認する。

ログインできるのは、店舗に顧客として登録済み（顧客レコードに同じメールアドレスがある）の人だけ。
登録されていないメールアドレスにはコードを送らない。ただし応答は登録済みの場合と同じにして、
どのメールアドレスが登録されているかを推測させない。

漏えい・総当たりへの備え:
- コードは平文で保存せず、ハッシュだけを持つ
- 有効期限は10分、試行は5回まで、同じメールアドレスへの発行は1時間に5回まで
- 登録済みかどうかで応答を変えない（どのメールアドレスが会員か分からないようにする）
"""

import hmac
import logging
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import keyed_hash
from app.models import CustomerAccount, CustomerLoginCode
from app.services import business_settings, mail
from app.services.customer_link import is_registered_customer_email, link_customer_records

logger = logging.getLogger(__name__)

CODE_TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 5
MAX_CODES_PER_EMAIL = 5
CODE_WINDOW = timedelta(hours=1)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _now() -> datetime:
    return datetime.now(UTC)


def _recent_code_count(db: Session, email: str) -> int:
    stmt = select(CustomerLoginCode).where(
        CustomerLoginCode.email == email,
        CustomerLoginCode.created_at >= _now() - CODE_WINDOW,
    )
    return len(list(db.execute(stmt).scalars().all()))


def _invalidate_unused_codes(db: Session, email: str) -> None:
    """新しいコードを出したら、同じメールアドレスの未使用コードは使えなくする。"""
    stmt = select(CustomerLoginCode).where(CustomerLoginCode.email == email, CustomerLoginCode.consumed_at.is_(None))
    for entry in db.execute(stmt).scalars().all():
        entry.consumed_at = _now()


def request_login_code(db: Session, email: str, *, app_url: str) -> None:
    """コードを発行してメールで送る。登録されていないメールアドレス・送りすぎの場合は何もしない
    （応答は呼び出し側で常に同じにする）。"""
    normalized = normalize_email(email)
    if not is_registered_customer_email(db, normalized):
        logger.info("顧客として登録されていないメールアドレスへのコード発行を見送りました")
        return
    if _recent_code_count(db, normalized) >= MAX_CODES_PER_EMAIL:
        logger.info("ワンタイムコードの発行上限に達しています")
        return

    _invalidate_unused_codes(db, normalized)
    code = f"{secrets.randbelow(10**6):06d}"
    db.add(
        CustomerLoginCode(
            email=normalized,
            code_hash=keyed_hash(code, "customer-login"),
            expires_at=_now() + CODE_TTL,
        )
    )
    db.commit()

    try:
        row = business_settings.get_settings_row(db)
        subject, body = business_settings.render(
            row,
            business_settings.LOGIN_CODE,
            {"code": code, "expires_minutes": str(int(CODE_TTL.total_seconds() // 60)), "app_url": app_url},
        )
        from_name, reply_to = business_settings.sender_options(row)
        mail.send_email(normalized, subject, body, from_name=from_name, reply_to=reply_to)
    except Exception:  # noqa: BLE001 — 送信できなくてもコードは発行済みで、顧客は再送できる
        logger.exception("ワンタイムコードのメール送信に失敗しました")


def _active_code(db: Session, email: str) -> CustomerLoginCode | None:
    stmt = (
        select(CustomerLoginCode)
        .where(
            CustomerLoginCode.email == email,
            CustomerLoginCode.consumed_at.is_(None),
            CustomerLoginCode.expires_at > _now(),
        )
        .order_by(CustomerLoginCode.created_at.desc())
        .limit(1)
        # 同時に何本も照合されても試行回数を正しく数えるため、行ロックを取る
        .with_for_update()
    )
    return db.execute(stmt).scalars().first()


def verify_login_code(db: Session, email: str, code: str) -> CustomerAccount | None:
    """コードが正しければアカウントを返す（初回はここで作成する）。失敗理由は呼び出し側に区別させない。

    ログインのたびに、メールアドレスが一致する店舗の顧客レコードを紐付ける。
    初回のアカウント作成時は、氏名・電話番号を顧客レコードから引き継ぐ（登録済みの情報を入力し直させない）。
    """
    normalized = normalize_email(email)
    entry = _active_code(db, normalized)
    if entry is None or entry.attempts >= MAX_ATTEMPTS:
        return None

    if not hmac.compare_digest(keyed_hash(code, "customer-login"), entry.code_hash):
        entry.attempts += 1
        db.commit()
        return None

    entry.consumed_at = _now()
    account = db.execute(select(CustomerAccount).where(CustomerAccount.email == normalized)).scalars().first()
    if account is not None and not account.is_active:
        # 店舗側で利用を止めたアカウントはログインさせない
        db.commit()
        return None

    if account is None:
        account = CustomerAccount(email=normalized)
        db.add(account)
        db.flush()

    customers = link_customer_records(db, account)
    if not customers:
        # コード発行後に顧客登録が解除された場合など。使える店舗が1つもなければログインさせない
        db.rollback()
        entry = _active_code(db, normalized)
        if entry is not None:
            entry.consumed_at = _now()
            db.commit()
        return None

    # お客様自身はプロフィールを変更できない（店舗が管理する）。ログインのたびに、店舗の顧客レコードの内容に揃える
    source = customers[0]
    account.name = source.name
    account.name_kana = source.name_kana
    account.phone = next((customer.phone for customer in customers if customer.phone), None)

    account.last_login_at = _now()
    db.commit()
    db.refresh(account)
    return account
