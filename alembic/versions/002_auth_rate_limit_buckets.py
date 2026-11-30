"""persist authentication rate-limit windows

Revision ID: 002
Revises: 001
"""

from alembic import op
import sqlalchemy as sa

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("auth_rate_limit_buckets"):
        op.create_table(
            "auth_rate_limit_buckets",
            sa.Column("key", sa.String(length=64), primary_key=True),
            sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("auth_rate_limit_buckets")
