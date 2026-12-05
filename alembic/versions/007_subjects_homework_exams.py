"""subjects, homework and exams

Revision ID: 007
Revises: 006
"""

from alembic import op
import sqlalchemy as sa

revision = "007"
down_revision = "006"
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

    if not _table_exists(inspector, "subjects"):
        op.create_table(
            "subjects",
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
                nullable=False,
            ),
            sa.Column("name", sa.String(length=100), nullable=False),
            sa.Column(
                "code", sa.String(length=30), nullable=False, server_default=""
            ),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.UniqueConstraint(
                "tenant_id", "class_id", "name", name="uq_subject_class_name"
            ),
        )
    _create_indexes(
        inspector,
        "subjects",
        {
            "ix_subjects_tenant_id": ["tenant_id"],
            "ix_subjects_class_id": ["class_id"],
            "ix_subject_tenant_class": ["tenant_id", "class_id"],
        },
    )

    if not _table_exists(inspector, "homework"):
        op.create_table(
            "homework",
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
                nullable=False,
            ),
            sa.Column(
                "subject_id",
                sa.String(length=36),
                sa.ForeignKey("subjects.id"),
                nullable=True,
            ),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("due_date", sa.String(length=10), nullable=False),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="assigned",
            ),
            sa.Column(
                "created_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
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
        "homework",
        {
            "ix_homework_tenant_id": ["tenant_id"],
            "ix_homework_class_id": ["class_id"],
            "ix_homework_subject_id": ["subject_id"],
            "ix_homework_created_by": ["created_by"],
            "ix_homework_status": ["status"],
            "ix_homework_tenant_class": ["tenant_id", "class_id"],
        },
    )

    if not _table_exists(inspector, "homework_submissions"):
        op.create_table(
            "homework_submissions",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "homework_id",
                sa.String(length=36),
                sa.ForeignKey("homework.id"),
                nullable=False,
            ),
            sa.Column(
                "student_id",
                sa.String(length=36),
                sa.ForeignKey("students.id"),
                nullable=False,
            ),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="submitted",
            ),
            sa.Column("content", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "grade", sa.String(length=20), nullable=False, server_default=""
            ),
            sa.Column("feedback", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "submitted_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "graded_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=True,
            ),
            sa.Column("graded_at", sa.DateTime(timezone=True), nullable=True),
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
                "tenant_id", "homework_id", "student_id", name="uq_homework_student"
            ),
        )
    _create_indexes(
        inspector,
        "homework_submissions",
        {
            "ix_homework_submissions_tenant_id": ["tenant_id"],
            "ix_homework_submissions_homework_id": ["homework_id"],
            "ix_homework_submissions_student_id": ["student_id"],
            "ix_homework_submission_tenant_homework": ["tenant_id", "homework_id"],
        },
    )

    if not _table_exists(inspector, "exams"):
        op.create_table(
            "exams",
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
                nullable=False,
            ),
            sa.Column(
                "subject_id",
                sa.String(length=36),
                sa.ForeignKey("subjects.id"),
                nullable=True,
            ),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column("exam_date", sa.String(length=10), nullable=False),
            sa.Column(
                "total_marks",
                sa.Integer(),
                nullable=False,
                server_default="100",
            ),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="scheduled",
            ),
            sa.Column(
                "created_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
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
        "exams",
        {
            "ix_exams_tenant_id": ["tenant_id"],
            "ix_exams_class_id": ["class_id"],
            "ix_exams_subject_id": ["subject_id"],
            "ix_exams_created_by": ["created_by"],
            "ix_exams_status": ["status"],
            "ix_exam_tenant_class": ["tenant_id", "class_id"],
        },
    )

    if not _table_exists(inspector, "exam_results"):
        op.create_table(
            "exam_results",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "exam_id",
                sa.String(length=36),
                sa.ForeignKey("exams.id"),
                nullable=False,
            ),
            sa.Column(
                "student_id",
                sa.String(length=36),
                sa.ForeignKey("students.id"),
                nullable=False,
            ),
            sa.Column(
                "marks_obtained",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column(
                "grade", sa.String(length=20), nullable=False, server_default=""
            ),
            sa.Column("remarks", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "recorded_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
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
                "tenant_id", "exam_id", "student_id", name="uq_exam_student"
            ),
        )
    _create_indexes(
        inspector,
        "exam_results",
        {
            "ix_exam_results_tenant_id": ["tenant_id"],
            "ix_exam_results_exam_id": ["exam_id"],
            "ix_exam_results_student_id": ["student_id"],
            "ix_exam_results_recorded_by": ["recorded_by"],
            "ix_exam_result_tenant_exam": ["tenant_id", "exam_id"],
        },
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in (
        "exam_results",
        "exams",
        "homework_submissions",
        "homework",
        "subjects",
    ):
        if _table_exists(inspector, table):
            op.drop_table(table)
