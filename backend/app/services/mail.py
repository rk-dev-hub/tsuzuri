"""メール送信。SMTP（ローカルは Mailpit）か、送信せずログに出す console。

送信に失敗しても呼び出し側の処理は止めない（ワンタイムコードは再送できるため）。
"""

import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from app.core.config import get_settings

logger = logging.getLogger(__name__)

BACKEND_SMTP = "smtp"
BACKEND_CONSOLE = "console"


def _send_via_smtp(message: EmailMessage) -> None:
    settings = get_settings()
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.send_message(message)


def sender(from_name: str | None = None, *, encode: bool = True) -> str:
    """送信元。アドレスは環境変数 MAIL_FROM のまま（ドメイン認証が必要なため）、送信者名だけを差し替えられる。"""
    configured = get_settings().mail_from
    name, address = parseaddr(configured)
    if not address:
        return configured
    display = from_name or name
    if not display:
        return address
    return formataddr((display, address)) if encode else f"{display} <{address}>"


def send_email(to: str, subject: str, body: str, *, from_name: str | None = None, reply_to: str | None = None) -> None:
    """from_name / reply_to は事業者設定（送信者名・返信先）。省略すれば環境変数の既定のまま。"""
    settings = get_settings()
    backend = settings.mail_backend

    if backend == BACKEND_CONSOLE:
        # 送信せずログに出すだけ（テスト・メールサーバーを用意しない環境向け）
        logger.info("メール送信（console）: subject=%s", subject)
        return

    message = EmailMessage()
    message["From"] = sender(from_name)
    if reply_to:
        message["Reply-To"] = reply_to
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    if backend == BACKEND_SMTP:
        _send_via_smtp(message)
    else:
        raise ValueError(f"未対応のメール送信方式です: {backend}")
