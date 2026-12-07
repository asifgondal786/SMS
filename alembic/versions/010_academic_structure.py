"""campuses, academic sessions and enrollments

Revision ID: 010
Revises: 009
"""

from alembic import op
import sqlalchemy as sa

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def _table_exists(inspector, name: str) -> bool:
    return inspector.has_table(name)


def _column_names(inspector, table: str) -> set[str]:
    if not _table_exists(inspector, table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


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

    if not _table_exists(inspector, "campuses"):
        op.create_table(
            "campuses",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("code", sa.String(length=40), nullable=False, server_default=""),
            sa.Column("address", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="active",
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
            sa.UniqueConstraint("tenant_id", "name", name="uq_campus_tenant_name"),
        )
    _create_indexes(
        inspector,
        "campuses",
        {
            "ix_campuses_tenant_id": ["tenant_id"],
            "ix_campuses_status": ["status"],
            "ix_campus_tenant_status": ["tenant_id", "status"],
        },
    )

    if not _table_exists(inspector, "academic_sessions"):
        op.create_table(
            "academic_sessions",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("start_date", sa.String(length=10), nullable=False),
            sa.Column("end_date", sa.String(length=10), nullable=False),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="active",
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
                "tenant_id", "name", name="uq_academic_session_tenant_name"
            ),
        )
    _create_indexes(
        inspector,
        "academic_sessions",
        {
            "ix_academic_sessions_tenant_id": ["tenant_id"],
            "ix_academic_sessions_status": ["status"],
            "ix_academic_session_tenant_status": ["tenant_id", "status"],
        },
    )

    class_columns = _column_names(inspector, "classes")
    if "campus_id" not in class_columns:
        op.add_column(
            "classes",
            sa.Column(
                "campus_id",
                sa.String(length=36),
                sa.ForeignKey("campuses.id"),
                nullable=True,
            ),
        )
    if "academic_session_id" not in class_columns:
        op.add_column(
            "classes",
            sa.Column(
                "academic_session_id",
                sa.String(length=36),
                sa.ForeignKey("academic_sessions.id"),
                nullable=True,
            ),
        )
    _create_indexes(
        inspector,
        "classes",
        {
            "ix_classes_campus_id": ["campus_id"],
            "ix_classes_academic_session_id": ["academic_session_id"],
        },
    )

    if not _table_exists(inspector, "enrollments"):
        op.create_table(
            "enrollments",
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
                "class_id",
                sa.String(length=36),
                sa.ForeignKey("classes.id"),
                nullable=False,
            ),
            sa.Column(
                "academic_session_id",
                sa.String(length=36),
                sa.ForeignKey("academic_sessions.id"),
                nullable=False,
            ),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="active",
            ),
            sa.Column(
                "enrolled_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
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
                "tenant_id",
                "student_id",
                "academic_session_id",
                name="uq_enrollment_student_session",
            ),
        )
    _create_indexes(
        inspector,
        "enrollments",
        {
            "ix_enrollments_tenant_id": ["tenant_id"],
            "ix_enrollments_student_id": ["student_id"],
            "ix_enrollments_class_id": ["class_id"],
            "ix_enrollments_academic_session_id": ["academic_session_id"],
            "ix_enrollments_status": ["status"],
            "ix_enrollment_tenant_class": ["tenant_id", "class_id"],
            "ix_enrollment_tenant_session": ["tenant_id", "academic_session_id"],
            "ix_enrollment_tenant_status": ["tenant_id", "status"],
        },
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _table_exists(inspector, "enrollments"):
        op.drop_table("enrollments")
    class_columns = _column_names(inspector, "classes")
    if "academic_session_id" in class_columns:
        op.drop_column("classes", "academic_session_id")
    if "campus_id" in class_columns:
        op.drop_column("classes", "campus_id")
    for table in ("academic_sessions", "campuses"):
        if _table_exists(inspector, table):
            op.drop_table(table)
