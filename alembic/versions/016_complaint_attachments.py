"""complaint attachments

Revision ID: 016
Revises: 015
"""

from alembic import op
import sqlalchemy as sa

revision = "016"
down_revision = "015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("complaint_attachments"):
        return
    op.create_table(
        "complaint_attachments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("complaint_id", sa.String(length=36), nullable=False),
        sa.Column("uploaded_by", sa.String(length=36), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "scan_status",
            sa.String(length=20),
            nullable=False,
            server_default="not_scanned",
        ),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"]),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_complaint_attachments_tenant_id",
        "complaint_attachments",
        ["tenant_id"],
    )
    op.create_index(
        "ix_complaint_attachments_complaint_id",
        "complaint_attachments",
        ["complaint_id"],
    )
    op.create_index(
        "ix_complaint_attachments_uploaded_by",
        "complaint_attachments",
        ["uploaded_by"],
    )
    op.create_index(
        "ix_complaint_attachment_tenant_complaint",
        "complaint_attachments",
        ["tenant_id", "complaint_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("complaint_attachments"):
        return
    indexes = {
        index["name"]
        for index in inspector.get_indexes("complaint_attachments")
        if index["name"]
    }
    for name in (
        "ix_complaint_attachment_tenant_complaint",
        "ix_complaint_attachments_uploaded_by",
        "ix_complaint_attachments_complaint_id",
        "ix_complaint_attachments_tenant_id",
    ):
        if name in indexes:
            op.drop_index(name, table_name="complaint_attachments")
    op.drop_table("complaint_attachments")
