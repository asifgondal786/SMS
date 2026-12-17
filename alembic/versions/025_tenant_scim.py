"""tenant SCIM 2.0 provisioning configuration

Revision ID: 025
Revises: 024
"""

from alembic import op
import sqlalchemy as sa

revision = "025"
down_revision = "024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("tenant_scim_configs"):
        op.create_table(
            "tenant_scim_configs",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column("token_hash", sa.String(length=64), nullable=True),
            sa.Column(
                "token_prefix",
                sa.String(length=24),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "created_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=True,
            ),
            sa.Column(
                "token_created_at", sa.DateTime(timezone=True), nullable=True
            ),
            sa.Column(
                "updated_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=True,
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
            ),
        )
        op.create_index(
            "ix_tenant_scim_configs_tenant_id",
            "tenant_scim_configs",
            ["tenant_id"],
            unique=True,
        )
        op.create_index(
            "ix_tenant_scim_configs_token_hash",
            "tenant_scim_configs",
            ["token_hash"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("tenant_scim_configs"):
        op.drop_table("tenant_scim_configs")
