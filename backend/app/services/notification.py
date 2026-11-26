"""顧客向け予約アプリの通知メール（予約確定・キャンセル）。

店舗への通知は初回リリースでは行わない（店舗は予約タイムラインで確認する）。
"""

import logging

from sqlalchemy.orm import Session

from app.core.timezone import JST
from app.models import Reservation, Store
from app.services import business_settings, mail

logger = logging.getLogger(__name__)

WEEKDAY_LABELS = ("月", "火", "水", "木", "金", "土", "日")


def format_slot(reservation: Reservation) -> str:
    """例: 2026年10月2日(金) 10:00〜11:00（顧客に見せる時刻は常にJST）"""
    start = reservation.start_at.astimezone(JST)
    end = reservation.end_at.astimezone(JST)
    return f"{start.year}年{start.month}月{start.day}日({WEEKDAY_LABELS[start.weekday()]}) {start:%H:%M}〜{end:%H:%M}"


def _values(store: Store, reservation: Reservation, ticket_label: str, staff_name: str | None) -> dict[str, str]:
    return {
        "store_name": store.name,
        "datetime": format_slot(reservation),
        "ticket": ticket_label,
        "staff": staff_name or "",
        "store_phone": store.phone or "",
    }


def send_reservation_confirmed(
    db: Session, to: str, store: Store, reservation: Reservation, ticket_label: str, staff_name: str | None
) -> None:
    _send(db, to, business_settings.RESERVATION_CONFIRMED, _values(store, reservation, ticket_label, staff_name))


def send_reservation_cancelled(
    db: Session, to: str, store: Store, reservation: Reservation, ticket_label: str, staff_name: str | None
) -> None:
    _send(db, to, business_settings.RESERVATION_CANCELLED, _values(store, reservation, ticket_label, staff_name))


def _send(db: Session, to: str, template: str, values: dict[str, str]) -> None:
    """通知を送れなくても予約・キャンセルそのものは成立させる（画面には結果が出ているため）。
    件名・本文・送信者名・返信先は事業者設定（services/business_settings.py）に従う。"""
    try:
        row = business_settings.get_settings_row(db)
        subject, body = business_settings.render(row, template, values)
        from_name, reply_to = business_settings.sender_options(row)
        mail.send_email(to, subject, body, from_name=from_name, reply_to=reply_to)
    except Exception:  # noqa: BLE001
        logger.exception("予約通知メールの送信に失敗しました")
