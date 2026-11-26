"""Claude API の呼び出し（Tsuzuri）。キー未設定・失敗・拒否・回数超過のときは None を返し、
呼び出し側がテンプレート文に切り替える。本文はログに残さない。"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal, TypeVar

import anthropic
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timezone import now_jst
from app.models import AiUsageLog

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high"]


@dataclass
class AiCall:
    task: str
    user_id: uuid.UUID | None
    system: str
    prompt: str
    effort: Effort = "low"


_client: anthropic.Anthropic | None = None


def _anthropic() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=get_settings().anthropic_api_key, timeout=20.0, max_retries=1)
    return _client


def used_last_hour(db: Session, user_id: uuid.UUID | None) -> int:
    if user_id is None:
        return 0
    since = now_jst() - timedelta(hours=1)
    stmt = select(func.count(AiUsageLog.id)).where(AiUsageLog.user_id == user_id, AiUsageLog.created_at >= since)
    return db.execute(stmt).scalar_one()


def rate_limited(db: Session, user_id: uuid.UUID | None) -> bool:
    return used_last_hour(db, user_id) >= get_settings().tsuzuri_ai_hourly_limit


def _log(db: Session, call: AiCall, *, ok: bool, fallback: bool, started: float, usage=None) -> None:
    db.add(
        AiUsageLog(
            user_id=call.user_id,
            task=call.task,
            model=get_settings().tsuzuri_ai_model,
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
            ok=ok,
            fallback=fallback,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
    )
    db.commit()


def generate[T: BaseModel](db: Session, call: AiCall, schema: type[T], fake: T | None = None) -> T | None:
    """構造化出力で 1 回呼ぶ。偽 AI モードなら fake を返す。"""
    settings = get_settings()
    started = time.monotonic()
    if settings.tsuzuri_fake_ai:
        _log(db, call, ok=True, fallback=False, started=started)
        return fake
    if not settings.anthropic_api_key:
        return None
    try:
        response = _anthropic().messages.parse(
            model=settings.tsuzuri_ai_model,
            max_tokens=2000,
            system=[{"type": "text", "text": call.system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": call.prompt}],
            output_config={"effort": call.effort},
            output_format=schema,
        )
    except anthropic.RateLimitError:
        logger.warning("Tsuzuri: Claude API の回数制限に達しました (%s)", call.task)
    except anthropic.APIStatusError as exc:
        logger.warning("Tsuzuri: Claude API エラー %s (%s)", exc.status_code, call.task)
    except anthropic.APIConnectionError:
        logger.warning("Tsuzuri: Claude API に接続できません (%s)", call.task)
    except Exception:  # noqa: BLE001 構造化出力の検証失敗なども含め、画面はテンプレートで続ける
        logger.exception("Tsuzuri: 応答を処理できませんでした (%s)", call.task)
    else:
        if response.stop_reason == "refusal" or response.parsed_output is None:
            logger.info("Tsuzuri: 応答が得られませんでした stop_reason=%s (%s)", response.stop_reason, call.task)
            _log(db, call, ok=False, fallback=True, started=started, usage=response.usage)
            return None
        _log(db, call, ok=True, fallback=False, started=started, usage=response.usage)
        return response.parsed_output
    _log(db, call, ok=False, fallback=True, started=started)
    return None
