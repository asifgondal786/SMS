"""announcements and notification deliveries

Revision ID: 008
Revises: 007
"""

from alembic import op
import sqlalchemy as sa

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def _table_exists(inspector, name: str) -> bool:
    return inspector.has_table(name)


def _index_names(inspector, table: str) -> set[str]:
    if not _table_exists(inspector, table):
        return set()
    return {
        index["name"]
        for index in inspector.get_indexes(table)
        if index["name"]
    }


def _create_indexes(inspector, table: str, wanted: dict[str, list[str]]) -> None:
    existing = _index_names(inspector, table)
    for name, columns in wanted.items():
        if name not in existing:
            op.create_index(name, table, columns)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _table_exists(inspector, "announcements"):
        op.create_table(
            "announcements",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "class_id",
                sa.String(length=36),
                sa.ForeignKey("classes.id"),
                nullable=True,
            ),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "audience",
                sa.String(length=20),
                nullable=False,
                server_default="school",
            ),
            sa.Column(
                "priority",
                sa.String(length=20),
                nullable=False,
                server_default="normal",
            ),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="draft",
            ),
            sa.Column("expires_on", sa.String(length=10), nullable=True),
            sa.Column(
                "created_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
        )
    _create_indexes(
        inspector,
        "announcements",
        {
            "ix_announcements_tenant_id": ["tenant_id"],
            "ix_announcements_class_id": ["class_id"],
            "ix_announcements_status": ["status"],
            "ix_announcements_created_by": ["created_by"],
            "ix_announcement_tenant_status": ["tenant_id", "status"],
            "ix_announcement_tenant_class": ["tenant_id", "class_id"],
        },
    )

    if not _table_exists(inspector, "notification_deliveries"):
        op.create_table(
            "notification_deliveries",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "notification_id",
                sa.String(length=36),
                sa.ForeignKey("notifications.id"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column(
                "channel",
                sa.String(length=20),
                nullable=False,
                server_default="email",
            ),
            sa.Column(
                "provider",
                sa.String(length=40),
                nullable=False,
                server_default="disabled",
            ),
            sa.Column(
                "recipient",
                sa.String(length=255),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "subject",
                sa.String(length=180),
                nullable=False,
                server_default="",
            ),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="pending",
            ),
            sa.Column(
                "attempts", sa.Integer(), nullable=False, server_default="0"
            ),
            sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.UniqueConstraint(
                "notification_id",
                "channel",
                name="uq_notification_delivery_channel",
            ),
        )
    _create_indexes(
        inspector,
        "notification_deliveries",
        {
            "ix_notification_deliveries_tenant_id": ["tenant_id"],
            "ix_notification_deliveries_notification_id": ["notification_id"],
            "ix_notification_deliveries_user_id": ["user_id"],
            "ix_notification_deliveries_status": ["status"],
            "ix_notification_delivery_tenant_status": ["tenant_id", "status"],
            "ix_notification_delivery_tenant_channel": ["tenant_id", "channel"],
        },
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in ("notification_deliveries", "announcements"):
        if _table_exists(inspector, table):
            op.drop_table(table)
