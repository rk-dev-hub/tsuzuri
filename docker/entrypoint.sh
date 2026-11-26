#!/bin/sh
set -eu

# 署名・暗号化の鍵。環境変数で渡されていなければ、初回起動時に生成してボリュームに保存する
if [ -z "${SECRET_KEY:-}" ] && [ ! -s "$SECRET_KEY_FILE" ]; then
  umask 077
  python -c "import secrets; print(secrets.token_urlsafe(48))" > "$SECRET_KEY_FILE"
  echo "SECRET_KEY を生成しました"
fi

alembic upgrade head

if [ "${SEED_DEMO:-1}" = "1" ]; then
  python -m scripts.seed_demo --if-empty
fi

exec "$@"
