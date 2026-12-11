"""auth tokens and email verification

Revision ID: 017
Revises: 016
"""

from alembic import op
import sqlalchemy as sa

revision = "017"
down_revision = "016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    if "email_verified" not in user_columns:
        op.add_column(
            "users",
            sa.Column(
                "email_verified",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
        )
    if "token_version" not in user_columns:
        op.add_column(
            "users",
            sa.Column(
                "token_version",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
        )
    if not inspector.has_table("auth_tokens"):
        op.create_table(
            "auth_tokens",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("user_id", sa.String(length=36), nullable=False),
            sa.Column("purpose", sa.String(length=40), nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("token_hash", name="uq_auth_token_hash"),
        )
        op.create_index(
            "ix_auth_tokens_user_id", "auth_tokens", ["user_id"]
        )
        op.create_index(
            "ix_auth_token_user_purpose", "auth_tokens", ["user_id", "purpose"]
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("auth_tokens"):
        indexes = {
            index["name"]
            for index in inspector.get_indexes("auth_tokens")
            if index["name"]
        }
        for name in ("ix_auth_token_user_purpose", "ix_auth_tokens_user_id"):
            if name in indexes:
                op.drop_index(name, table_name="auth_tokens")
        op.drop_table("auth_tokens")
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    if "token_version" in user_columns:
        op.drop_column("users", "token_version")
    if "email_verified" in user_columns:
        op.drop_column("users", "email_verified")
