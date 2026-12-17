"""tenant OIDC single sign-on tables

Revision ID: 024
Revises: 023
"""

from alembic import op
import sqlalchemy as sa

revision = "024"
down_revision = "023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("tenant_sso_configs"):
        op.create_table(
            "tenant_sso_configs",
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
            sa.Column(
                "provider_label",
                sa.String(length=120),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "issuer",
                sa.String(length=500),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "client_id",
                sa.String(length=255),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "client_secret_encrypted",
                sa.Text(),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "scopes",
                sa.String(length=255),
                nullable=False,
                server_default="openid email profile",
            ),
            sa.Column(
                "allowed_domains_json",
                sa.Text(),
                nullable=False,
                server_default="[]",
            ),
            sa.Column(
                "default_role",
                sa.String(length=40),
                nullable=False,
                server_default="student",
            ),
            sa.Column(
                "jit_provisioning",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column(
                "updated_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=True,
            ),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_tenant_sso_configs_tenant_id",
            "tenant_sso_configs",
            ["tenant_id"],
            unique=True,
        )

    if not inspector.has_table("sso_login_states"):
        op.create_table(
            "sso_login_states",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column("state_hash", sa.String(length=64), nullable=False),
            sa.Column("nonce", sa.String(length=128), nullable=False),
            sa.Column(
                "code_verifier_encrypted",
                sa.Text(),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "redirect_uri",
                sa.String(length=500),
                nullable=False,
                server_default="",
            ),
            sa.Column("mock_email", sa.String(length=255), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_sso_login_states_tenant_id",
            "sso_login_states",
            ["tenant_id"],
            unique=False,
        )
        op.create_index(
            "ix_sso_login_states_state_hash",
            "sso_login_states",
            ["state_hash"],
            unique=True,
        )

    if not inspector.has_table("sso_exchange_codes"):
        op.create_table(
            "sso_exchange_codes",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column("code_hash", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_sso_exchange_codes_tenant_id",
            "sso_exchange_codes",
            ["tenant_id"],
            unique=False,
        )
        op.create_index(
            "ix_sso_exchange_codes_user_id",
            "sso_exchange_codes",
            ["user_id"],
            unique=False,
        )
        op.create_index(
            "ix_sso_exchange_codes_code_hash",
            "sso_exchange_codes",
            ["code_hash"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in ("sso_exchange_codes", "sso_login_states", "tenant_sso_configs"):
        if inspector.has_table(table):
            op.drop_table(table)
