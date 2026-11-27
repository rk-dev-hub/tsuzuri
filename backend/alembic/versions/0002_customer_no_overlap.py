"""reservations: no overlapping reservations for the same customer

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-27 09:50:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 既存データに重なりがあると制約を張れない。予約を勝手に変えず、移行を止めて知らせる
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (
            SELECT 1 FROM reservations a JOIN reservations b
              ON a.customer_id = b.customer_id AND a.id < b.id
             AND a.status IN ('confirmed', 'completed') AND b.status IN ('confirmed', 'completed')
             AND tstzrange(a.start_at, a.end_at, '[)') && tstzrange(b.start_at, b.end_at, '[)')
          ) THEN
            RAISE EXCEPTION '同じ顧客の時間が重なる予約があります。どちらかをキャンセルしてから再実行してください';
          END IF;
        END $$;
        """
    )
    # 同じ顧客の予約（確定・完了）の時間帯の重なりを DB で禁止する（同時予約の最後の砦）
    op.execute(
        "ALTER TABLE reservations ADD CONSTRAINT reservations_no_overlap_per_customer "
        "EXCLUDE USING gist (customer_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&) "
        "WHERE (status IN ('confirmed', 'completed'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE reservations DROP CONSTRAINT reservations_no_overlap_per_customer")
