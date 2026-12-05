"""AI student progress reports

Revision ID: 006
Revises: 005
"""

from alembic import op
import sqlalchemy as sa

revision = "006"
down_revision = "005"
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


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _table_exists(inspector, "ai_progress_reports"):
        op.create_table(
            "ai_progress_reports",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "student_id",
                sa.String(length=36),
                sa.ForeignKey("students.id"),
                nullable=False,
            ),
            sa.Column(
                "requested_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column(
                "status",
                sa.String(length=30),
                nullable=False,
                server_default="draft",
            ),
            sa.Column(
                "provider",
                sa.String(length=60),
                nullable=False,
                server_default="disabled",
            ),
            sa.Column(
                "model",
                sa.String(length=120),
                nullable=False,
                server_default="",
            ),
            sa.Column(
                "prompt_version",
                sa.String(length=40),
                nullable=False,
                server_default="progress-v1",
            ),
            sa.Column("input_refs", sa.JSON(), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("strengths", sa.JSON(), nullable=False),
            sa.Column("areas_to_review", sa.JSON(), nullable=False),
            sa.Column(
                "attendance_trend", sa.Text(), nullable=False, server_default=""
            ),
            sa.Column("subject_trends", sa.JSON(), nullable=False),
            sa.Column("suggested_learning_support", sa.JSON(), nullable=False),
            sa.Column("evidence_references", sa.JSON(), nullable=False),
            sa.Column("safety_flags", sa.JSON(), nullable=False),
            sa.Column(
                "generated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "reviewed_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=True,
            ),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("review_note", sa.Text(), nullable=False, server_default=""),
            sa.Column("parent_visible_version", sa.JSON(), nullable=True),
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

    indexes = _index_names(inspector, "ai_progress_reports")
    wanted = {
        "ix_ai_progress_reports_tenant_id": ["tenant_id"],
        "ix_ai_progress_reports_student_id": ["student_id"],
        "ix_ai_progress_reports_requested_by": ["requested_by"],
        "ix_ai_progress_reports_status": ["status"],
        "ix_ai_report_tenant_student": ["tenant_id", "student_id"],
        "ix_ai_report_tenant_status": ["tenant_id", "status"],
    }
    for name, columns in wanted.items():
        if name not in indexes:
            op.create_index(name, "ai_progress_reports", columns)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _table_exists(inspector, "ai_progress_reports"):
        op.drop_table("ai_progress_reports")
