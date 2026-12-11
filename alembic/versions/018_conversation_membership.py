"""conversation membership lifecycle

Revision ID: 018
Revises: 017
"""

from alembic import op
import sqlalchemy as sa

revision = "018"
down_revision = "017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {
        column["name"]
        for column in inspector.get_columns("conversation_members")
    }
    if "role_in_group" not in columns:
        op.add_column(
            "conversation_members",
            sa.Column(
                "role_in_group",
                sa.String(length=30),
                nullable=False,
                server_default="member",
            ),
        )
    if "added_by" not in columns:
        op.add_column(
            "conversation_members",
            sa.Column("added_by", sa.String(length=36), nullable=True),
        )
    if "joined_at" not in columns:
        op.add_column(
            "conversation_members",
            sa.Column(
                "joined_at", sa.DateTime(timezone=True), nullable=True
            ),
        )
        op.execute(
            sa.text(
                "UPDATE conversation_members "
                "SET joined_at = CURRENT_TIMESTAMP "
                "WHERE joined_at IS NULL"
            )
        )
    if "status" not in columns:
        op.add_column(
            "conversation_members",
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="active",
            ),
        )
    if "removed_at" not in columns:
        op.add_column(
            "conversation_members",
            sa.Column(
                "removed_at", sa.DateTime(timezone=True), nullable=True
            ),
        )
    if "removed_by" not in columns:
        op.add_column(
            "conversation_members",
            sa.Column("removed_by", sa.String(length=36), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {
        column["name"]
        for column in inspector.get_columns("conversation_members")
    }
    for name in (
        "removed_by",
        "removed_at",
        "status",
        "joined_at",
        "added_by",
        "role_in_group",
    ):
        if name in columns:
            op.drop_column("conversation_members", name)
