"""preserve correction originals and enforce one active booking per slot

Revision ID: 005
Revises: 004
"""

from alembic import op
import sqlalchemy as sa

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    columns = {
        column["name"]
        for column in inspector.get_columns("attendance_corrections")
    }
    if "original_status" not in columns:
        op.add_column(
            "attendance_corrections",
            sa.Column(
                "original_status",
                sa.String(length=20),
                nullable=False,
                server_default="",
            ),
        )

    indexes = {
        index["name"]
        for index in inspector.get_indexes("meeting_bookings")
        if index["name"]
    }
    if "uq_meeting_booking_active_slot" not in indexes:
        op.create_index(
            "uq_meeting_booking_active_slot",
            "meeting_bookings",
            ["slot_id"],
            unique=True,
            postgresql_where=sa.text("status in ('requested', 'confirmed')"),
            sqlite_where=sa.text("status in ('requested', 'confirmed')"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    indexes = {
        index["name"]
        for index in inspector.get_indexes("meeting_bookings")
        if index["name"]
    }
    if "uq_meeting_booking_active_slot" in indexes:
        op.drop_index("uq_meeting_booking_active_slot", table_name="meeting_bookings")

    columns = {
        column["name"]
        for column in inspector.get_columns("attendance_corrections")
    }
    if "original_status" in columns:
        with op.batch_alter_table("attendance_corrections") as batch:
            batch.drop_column("original_status")
