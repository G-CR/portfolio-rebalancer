"""Persist the optional V1.5 strategy and its two cash balances."""

import sqlalchemy as sa
from alembic import op

revision = "20261215_0014"
down_revision = "20261121_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("valuation_strategy", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    op.drop_column("settings", "valuation_strategy")
