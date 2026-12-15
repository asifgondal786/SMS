"""tenant IP allow-list columns

Revision ID: 023
Revises: 022
"""

from alembic import op
import sqlalchemy as sa

revision = "023"
down_revision = "022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("tenant_settings"):
        return
    columns = {column["name"] for column in inspector.get_columns("tenant_settings")}
    if "ip_allowlist_enabled" not in columns:
        op.add_column(
            "tenant_settings",
            sa.Column(
                "ip_allowlist_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )
    if "ip_allowlist_json" not in columns:
        op.add_column(
            "tenant_settings",
            sa.Column(
                "ip_allowlist_json",
                sa.Text(),
                nullable=False,
                server_default="[]",
            ),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("tenant_settings"):
        return
    columns = {column["name"] for column in inspector.get_columns("tenant_settings")}
    if "ip_allowlist_json" in columns:
        op.drop_column("tenant_settings", "ip_allowlist_json")
    if "ip_allowlist_enabled" in columns:
        op.drop_column("tenant_settings", "ip_allowlist_enabled")
