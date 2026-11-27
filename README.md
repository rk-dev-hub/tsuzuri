# Tsuzuri

予約制のパーソナルジム・スタジオ向けの顧客管理アプリです。予約・カルテ・回数券をひとつにまとめ、AI アシスタント「Tsuzuri」が日々の接客を手伝います。

- **予約表** スタッフごとのタイムラインで、ドラッグして時間や担当を変更
- **顧客カルテ** 来店の流れ・メモ・チケット・注意事項を 1 画面に
- **回数券** 購入時は前受金、来店時に売上として計上。期限切れや無断キャンセルも自動で反映
- **営業終了と売上レポート** 日ごとの締め、日別・プラン別・担当別の集計
- **フォロー** 期限が近い・来店の間隔が空いたお客様を記録から自動で抽出
- **管理** 店舗・スタッフ・シフト・チケットプラン・メール文面・操作ログ・管理者の 2 段階認証
- **お客様向け API** 予約アプリ（[Shiori](https://github.com/rk-dev-hub/shiori)）からの Web 予約に対応

### Tsuzuri（AI アシスタント）

- **来店前ブリーフィング** 前回までの様子・今日気をつけること・提案・話題のきっかけを 30 秒で読める形に
- **メモの清書** 走り書きを種類ごとに整えた下書きに
- **フォローの連絡文** 理由に合わせた文面を、ていねい／親しみやすくの 2 通りで
- **売上レポートのひとこと解説**

お客様の氏名などの個人情報は AI に送らず、表示するときに差し込みます。API キーがなくても、テンプレートの文面で同じ機能が使えます。

## ローカルで起動する

必要なのは Docker だけです。

```bash
git clone https://github.com/rk-dev-hub/tsuzuri.git
cd tsuzuri
docker compose up -d --build
```

http://localhost:3500 を開き、体験用のアカウントでログインします（初回ログイン時にパスワードの変更を求められます）。

| 権限 | メールアドレス | パスワード |
| --- | --- | --- |
| 管理者 | admin@example.com | ChangeMe123! |
| スタッフ | sato@example.com | Password123! |

- お客様に送られるメールは http://localhost:8026 （Mailpit）で確認できます。
- デモデータを最初の状態に戻すには `docker compose exec app python -m scripts.seed_demo --force` を実行します。
- 止めるときは `docker compose down`、データも消すときは `docker compose down -v` です。

## AI 機能を使う

AI 機能を使うには、各自で [Claude API](https://console.anthropic.com/) のキーを発行し、`.env` に設定してから起動し直してください。

```bash
cp .env.example .env
# .env の ANTHROPIC_API_KEY= にキーを書く
docker compose up -d
```

## 技術構成

- 画面: React / TypeScript / Vite / Tailwind CSS / TanStack Query
- API: Python / FastAPI / SQLAlchemy / Alembic
- DB: PostgreSQL
