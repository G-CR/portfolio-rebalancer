"""Carry forward earmarked cash without activating the old two-pool ledger."""

import sqlalchemy as sa
from alembic import op

revision = "20261226_0015"
down_revision = "20261215_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("csi_reserve_cny", sa.Numeric(28, 12), nullable=True))
    op.execute("""
        UPDATE settings
        SET csi_reserve_cny = (valuation_strategy->>'csi_cash')::numeric
                            + (valuation_strategy->>'csi_repo')::numeric
        WHERE valuation_strategy->>'holding_id' IN (
            SELECT id::text FROM holdings WHERE symbol = '510300' AND is_active
        )
    """)


def downgrade() -> None:
    op.drop_column("settings", "csi_reserve_cny")
