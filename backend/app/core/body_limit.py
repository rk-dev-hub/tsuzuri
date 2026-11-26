"""リクエストボディの上限サイズ。

FastAPI/Starlette は既定でボディサイズの上限を持たず、認証済みの利用者（今のところ、事業者設定の
アイコンアップロードだけがまとまったサイズのボディを受け取る）が意図的に・誤って巨大なボディを送ると、
JSON へのパース時にサーバーのメモリを圧迫しうる。ここで ASGI レベルの上限を設け、超えたら
ルートハンドラに渡す前に 413 を返す（Content-Length を詐称した・分割送信のボディにも対応する）。
"""

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_REJECT_BODY = json.dumps({"detail": "リクエストが大きすぎます"}).encode("utf-8")

# アイコン画像（200KB まで）を十分に余裕を持って収められ、
# それでいて巨大なペイロードでのメモリ圧迫は防げる大きさ。
MAX_BODY_BYTES = 2 * 1024 * 1024  # 2MB


class MaxBodySizeMiddleware:
    """Content-Length ヘッダーと、実際に届いたバイト数の両方を上限と照合する。"""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_bytes:
                    await self._reject(send)
                    return
            except ValueError:
                pass  # 不正な値はルート側の通常のバリデーションに任せる

        seen = 0

        async def limited_receive() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes:
                    raise _BodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            await self._reject(send)

    async def _reject(self, send: Send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": _REJECT_BODY})


class _BodyTooLarge(Exception):
    pass
