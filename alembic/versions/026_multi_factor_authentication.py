"""tenant multi-factor authentication (TOTP) tables

Revision ID: 026
Revises: 025
"""

from alembic import op
import sqlalchemy as sa

revision = "026"
down_revision = "025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("user_mfa_settings"):
        op.create_table(
            "user_mfa_settings",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column(
                "enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column(
                "secret_encrypted",
                sa.Text(),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "pending_secret_encrypted",
                sa.Text(),
                nullable=False,
                server_default="",
            ),
            sa.Column("last_used_step", sa.Integer(), nullable=True),
            sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_user_mfa_settings_user_id",
            "user_mfa_settings",
            ["user_id"],
            unique=True,
        )

    if not inspector.has_table("user_mfa_recovery_codes"):
        op.create_table(
            "user_mfa_recovery_codes",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column("code_hash", sa.String(length=64), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_user_mfa_recovery_codes_user_id",
            "user_mfa_recovery_codes",
            ["user_id"],
            unique=False,
        )
        op.create_index(
            "ix_user_mfa_recovery_codes_code_hash",
            "user_mfa_recovery_codes",
            ["code_hash"],
            unique=True,
        )

    if not inspector.has_table("mfa_challenges"):
        op.create_table(
            "mfa_challenges",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "purpose",
                sa.String(length=20),
                nullable=False,
                server_default="verify",
            ),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_mfa_challenges_user_id",
            "mfa_challenges",
            ["user_id"],
            unique=False,
        )
        op.create_index(
            "ix_mfa_challenges_tenant_id",
            "mfa_challenges",
            ["tenant_id"],
            unique=False,
        )
        op.create_index(
            "ix_mfa_challenges_token_hash",
            "mfa_challenges",
            ["token_hash"],
            unique=True,
        )

    if not inspector.has_table("mfa_attempt_lockouts"):
        op.create_table(
            "mfa_attempt_lockouts",
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                primary_key=True,
            ),
            sa.Column(
                "failed_attempts",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )

    if not inspector.has_table("tenant_mfa_settings"):
        op.create_table(
            "tenant_mfa_settings",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "policy",
                sa.String(length=20),
                nullable=False,
                server_default="optional",
            ),
            sa.Column(
                "trust_idp_mfa",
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
            "ix_tenant_mfa_settings_tenant_id",
            "tenant_mfa_settings",
            ["tenant_id"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in (
        "tenant_mfa_settings",
        "mfa_attempt_lockouts",
        "mfa_challenges",
        "user_mfa_recovery_codes",
        "user_mfa_settings",
    ):
        if inspector.has_table(table):
            op.drop_table(table)
