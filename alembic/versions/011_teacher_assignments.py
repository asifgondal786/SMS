"""teacher assignments

Revision ID: 011
Revises: 010
"""

from alembic import op
import sqlalchemy as sa

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None


def _has_table(inspector, name: str) -> bool:
    return inspector.has_table(name)


def _index_names(inspector, table: str) -> set[str]:
    if not _has_table(inspector, table):
        return set()
    return {index["name"] for index in inspector.get_indexes(table) if index["name"]}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_table(inspector, "teacher_assignments"):
        op.create_table(
            "teacher_assignments",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "teacher_user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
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
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="active",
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
            sa.UniqueConstraint(
                "tenant_id",
                "teacher_user_id",
                "class_id",
                "subject_id",
                name="uq_teacher_assignment",
            ),
        )

    existing = _index_names(inspector, "teacher_assignments")
    for name, columns in {
        "ix_teacher_assignments_tenant_id": ["tenant_id"],
        "ix_teacher_assignments_teacher_user_id": ["teacher_user_id"],
        "ix_teacher_assignments_class_id": ["class_id"],
        "ix_teacher_assignments_subject_id": ["subject_id"],
        "ix_teacher_assignments_status": ["status"],
        "ix_teacher_assignments_created_by": ["created_by"],
        "ix_teacher_assignment_tenant_teacher": ["tenant_id", "teacher_user_id"],
        "ix_teacher_assignment_tenant_class": ["tenant_id", "class_id"],
        "ix_teacher_assignment_tenant_status": ["tenant_id", "status"],
    }.items():
        if name not in existing:
            op.create_index(name, "teacher_assignments", columns)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_table(inspector, "teacher_assignments"):
        op.drop_table("teacher_assignments")
