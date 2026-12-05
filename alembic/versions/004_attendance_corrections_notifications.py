"""attendance corrections and in-app notifications

Revision ID: 004
Revises: 003
"""

from alembic import op
import sqlalchemy as sa

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def _table_exists(inspector, name: str) -> bool:
    return inspector.has_table(name)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _table_exists(inspector, "attendance_corrections"):
        op.create_table(
            "attendance_corrections",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "attendance_record_id",
                sa.String(length=36),
                sa.ForeignKey("attendance_records.id"),
                nullable=False,
            ),
            sa.Column(
                "requested_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column("requested_status", sa.String(length=20), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "status",
                sa.String(length=30),
                nullable=False,
                server_default="pending",
            ),
            sa.Column(
                "reviewed_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=True,
            ),
            sa.Column(
                "reviewed_at", sa.DateTime(timezone=True), nullable=True
            ),
            sa.Column("review_note", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
        )
        op.create_index(
            "ix_attendance_corrections_tenant_id",
            "attendance_corrections",
            ["tenant_id"],
        )
        op.create_index(
            "ix_attendance_corrections_attendance_record_id",
            "attendance_corrections",
            ["attendance_record_id"],
        )
        op.create_index(
            "ix_attendance_corrections_requested_by",
            "attendance_corrections",
            ["requested_by"],
        )
        op.create_index(
            "ix_attendance_corrections_status",
            "attendance_corrections",
            ["status"],
        )
        op.create_index(
            "ix_attendance_correction_tenant_status",
            "attendance_corrections",
            ["tenant_id", "status"],
        )

    if not _table_exists(inspector, "notifications"):
        op.create_table(
            "notifications",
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
            sa.Column(
                "category",
                sa.String(length=60),
                nullable=False,
                server_default="general",
            ),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "resource_type",
                sa.String(length=60),
                nullable=False,
                server_default="",
            ),
            sa.Column("resource_id", sa.String(length=36), nullable=True),
            sa.Column("dedupe_key", sa.String(length=160), nullable=True),
            sa.Column(
                "read_at", sa.DateTime(timezone=True), nullable=True
            ),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.UniqueConstraint(
                "tenant_id",
                "user_id",
                "dedupe_key",
                name="uq_notification_dedupe",
            ),
        )
        op.create_index(
            "ix_notifications_tenant_id", "notifications", ["tenant_id"]
        )
        op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
        op.create_index(
            "ix_notification_user_unread",
            "notifications",
            ["tenant_id", "user_id", "read_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _table_exists(inspector, "notifications"):
        op.drop_table("notifications")
    if _table_exists(inspector, "attendance_corrections"):
        op.drop_table("attendance_corrections")
