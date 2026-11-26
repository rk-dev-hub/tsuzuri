import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog, User


def record(
    db: Session,
    actor: User | None,
    action: str,
    target_type: str,
    target_id: uuid.UUID | str | None = None,
    *,
    store_id: uuid.UUID | None = None,
    detail: dict[str, Any] | None = None,
    actor_label: str | None = None,
) -> None:
    """お金・権限・設定に関わる操作を記録する。呼び出し側のトランザクションに含める。"""
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            actor_label=actor_label or (f"{actor.name}（{actor.email}）" if actor else "システム"),
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id else None,
            store_id=store_id,
            detail=detail,
        )
    )
