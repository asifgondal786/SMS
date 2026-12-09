"""suggestion responses

Revision ID: 012
Revises: 011
"""

from alembic import op
import sqlalchemy as sa

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def _column_names(inspector, table: str) -> set[str]:
    if not inspector.has_table(table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = _column_names(inspector, "suggestions")
    if "response" not in columns:
        op.add_column(
            "suggestions",
            sa.Column("response", sa.Text(), nullable=False, server_default=""),
        )
    if "responded_at" not in columns:
        op.add_column(
            "suggestions",
            sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        )
    indexes = {
        index["name"]
        for index in inspector.get_indexes("suggestions")
        if index["name"]
    } if inspector.has_table("suggestions") else set()
    if "ix_suggestion_tenant_published" not in indexes:
        op.create_index(
            "ix_suggestion_tenant_published",
            "suggestions",
            ["tenant_id", "published"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {
        index["name"]
        for index in inspector.get_indexes("suggestions")
        if index["name"]
    } if inspector.has_table("suggestions") else set()
    if "ix_suggestion_tenant_published" in indexes:
        op.drop_index("ix_suggestion_tenant_published", table_name="suggestions")
    columns = _column_names(inspector, "suggestions")
    if "responded_at" in columns:
        op.drop_column("suggestions", "responded_at")
    if "response" in columns:
        op.drop_column("suggestions", "response")
