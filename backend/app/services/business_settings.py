"""事業者設定（名前・アイコン・顧客向けメールの送信者と文面）。

メールの文面は、既定の文面に対して事業者が件名・本文を上書きできる。`{store_name}` のような
差し込み項目を使え、使える項目はメールの種類ごとに決まっている（未知の項目は保存時に弾く）。
値が空の差し込み項目を含む行は、その行ごと消す（例: 担当が指名なしなら「担当: {staff}」の行は出さない）。
"""

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import BusinessSettings
from app.services.errors import ServiceError

DEFAULT_BUSINESS_NAME = "Shiori"
ICON_MAX_BYTES = 200 * 1024
ICON_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp"}  # SVG はスクリプトを含められるため受け付けない
SUBJECT_MAX = 200
BODY_MAX = 5000

LOGIN_CODE = "login_code"
RESERVATION_CONFIRMED = "reservation_confirmed"
RESERVATION_CANCELLED = "reservation_cancelled"

_RESERVATION_PLACEHOLDERS = {
    "business_name": "事業者名",
    "store_name": "店舗名",
    "datetime": "予約の日時（例: 2026年10月2日(金) 10:00〜11:00）",
    "ticket": "予約で使うチケット名",
    "staff": "担当者名（指名なしのときは空）",
    "store_phone": "店舗の電話番号（未登録なら空）",
}

_RESERVATION_BODY = (
    "{lead}\n\n店舗: {store_name}\n日時: {datetime}\n内容: {ticket}\n担当: {staff}\n店舗電話: {store_phone}\n"
)


@dataclass(frozen=True)
class TemplateSpec:
    key: str
    label: str
    subject: str
    body: str
    placeholders: dict[str, str]
    required: tuple[str, ...] = ()


TEMPLATES: dict[str, TemplateSpec] = {
    LOGIN_CODE: TemplateSpec(
        key=LOGIN_CODE,
        label="ログインコード",
        subject="【{business_name}】予約サイトのログインコード",
        body=(
            "予約サイトのログインコードをお送りします。\n\n"
            "    {code}\n\n"
            "このコードは{expires_minutes}分間有効です。画面に入力してログインしてください。\n"
            "心当たりがない場合は、このメールを破棄してください。\n\n"
            "{app_url}\n"
        ),
        placeholders={
            "business_name": "事業者名",
            "code": "6桁のログインコード（本文に必須）",
            "expires_minutes": "コードの有効時間（分）",
            "app_url": "予約サイトのURL",
        },
        required=("code",),
    ),
    RESERVATION_CONFIRMED: TemplateSpec(
        key=RESERVATION_CONFIRMED,
        label="予約確定",
        subject="【{store_name}】ご予約を承りました",
        body=_RESERVATION_BODY.replace("{lead}", "ご予約を承りました。当日お待ちしております。"),
        placeholders=_RESERVATION_PLACEHOLDERS,
    ),
    RESERVATION_CANCELLED: TemplateSpec(
        key=RESERVATION_CANCELLED,
        label="予約キャンセル",
        subject="【{store_name}】ご予約をキャンセルしました",
        body=_RESERVATION_BODY.replace("{lead}", "以下のご予約をキャンセルしました。"),
        placeholders=_RESERVATION_PLACEHOLDERS,
    ),
}

_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


def get_settings_row(db: Session) -> BusinessSettings | None:
    return db.get(BusinessSettings, 1)


def get_or_create(db: Session) -> BusinessSettings:
    row = db.get(BusinessSettings, 1)
    if row is None:
        row = BusinessSettings(id=1)
        db.add(row)
        db.flush()
    return row


def business_name(row: BusinessSettings | None) -> str:
    return (row.business_name if row and row.business_name else None) or DEFAULT_BUSINESS_NAME


def _placeholders_in(text: str) -> set[str]:
    return set(_PLACEHOLDER.findall(text))


def validate_template(key: str, subject: str, body: str) -> None:
    spec = TEMPLATES.get(key)
    if spec is None:
        raise ServiceError("不明なメールの種類です", status_code=422)
    if not subject.strip() or not body.strip():
        raise ServiceError(f"{spec.label}の件名と本文を入力してください", status_code=422)
    if len(subject) > SUBJECT_MAX or len(body) > BODY_MAX:
        raise ServiceError(f"{spec.label}の件名は{SUBJECT_MAX}文字、本文は{BODY_MAX}文字までです", status_code=422)
    if "\n" in subject or "\r" in subject:
        raise ServiceError(f"{spec.label}の件名は1行で入力してください", status_code=422)
    unknown = (_placeholders_in(subject) | _placeholders_in(body)) - set(spec.placeholders)
    if unknown:
        names = "、".join("{" + name + "}" for name in sorted(unknown))
        raise ServiceError(f"{spec.label}に使えない差し込み項目があります: {names}", status_code=422)
    missing = [name for name in spec.required if name not in _placeholders_in(body)]
    if missing:
        raise ServiceError(f"{spec.label}の本文には {{{missing[0]}}} が必要です", status_code=422)


def _fill(template: str, values: dict[str, str]) -> str:
    """差し込む。値が空の項目を含む行は行ごと消す（件名など 1 行のものは空文字で置き換える）。"""
    lines = []
    for line in template.split("\n"):
        names = _placeholders_in(line)
        if names and any(not values.get(name) for name in names) and "\n" in template:
            # 本文の行: 空の項目があればその行を出さない（行頭・行末の空白行は最後に整える）
            continue
        lines.append(_PLACEHOLDER.sub(lambda m: values.get(m.group(1), ""), line))
    return "\n".join(lines)


def render(row: BusinessSettings | None, key: str, values: dict[str, str]) -> tuple[str, str]:
    """件名と本文を作る。保存された文面があればそれを、なければ（または壊れていれば）既定の文面を使う。"""
    spec = TEMPLATES[key]
    values = {"business_name": business_name(row), **values}
    saved = (row.mail_templates or {}).get(key) if row else None
    subject_tpl, body_tpl = spec.subject, spec.body
    if isinstance(saved, dict) and saved.get("subject") and saved.get("body"):
        try:
            validate_template(key, saved["subject"], saved["body"])
            subject_tpl, body_tpl = saved["subject"], saved["body"]
        except ServiceError:
            pass  # 保存後に項目の仕様が変わった場合などは、既定の文面に戻す
    subject = _fill(subject_tpl, values).replace("\n", " ").strip()
    body = _fill(body_tpl, values)
    return subject, body


def sender_options(row: BusinessSettings | None) -> tuple[str | None, str | None]:
    """(送信者名, 返信先)。"""
    return (row.mail_from_name if row else None) or None, (row.mail_reply_to if row else None) or None
