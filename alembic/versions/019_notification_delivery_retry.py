"""notification delivery retry scheduling

Revision ID: 019
Revises: 018
"""

from alembic import op
import sqlalchemy as sa

revision = "019"
down_revision = "018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {
        column["name"]
        for column in inspector.get_columns("notification_deliveries")
    }
    if "next_attempt_at" not in columns:
        op.add_column(
            "notification_deliveries",
            sa.Column(
                "next_attempt_at", sa.DateTime(timezone=True), nullable=True
            ),
        )
    indexes = {
        index["name"]
        for index in inspector.get_indexes("notification_deliveries")
    }
    if "ix_notification_deliveries_next_attempt_at" not in indexes:
        op.create_index(
            "ix_notification_deliveries_next_attempt_at",
            "notification_deliveries",
            ["next_attempt_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {
        index["name"]
        for index in inspector.get_indexes("notification_deliveries")
    }
    if "ix_notification_deliveries_next_attempt_at" in indexes:
        op.drop_index(
            "ix_notification_deliveries_next_attempt_at",
            table_name="notification_deliveries",
        )
    columns = {
        column["name"]
        for column in inspector.get_columns("notification_deliveries")
    }
    if "next_attempt_at" in columns:
        op.drop_column("notification_deliveries", "next_attempt_at")
