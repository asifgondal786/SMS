"""delegation reasons

Revision ID: 013
Revises: 012
"""

from alembic import op
import sqlalchemy as sa

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None


def _column_names(inspector, table: str) -> set[str]:
    if not inspector.has_table(table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = _column_names(inspector, "delegated_permissions")
    if "reason" not in columns and inspector.has_table("delegated_permissions"):
        op.add_column(
            "delegated_permissions",
            sa.Column("reason", sa.String(length=500), nullable=False, server_default=""),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = _column_names(inspector, "delegated_permissions")
    if "reason" in columns:
        op.drop_column("delegated_permissions", "reason")
