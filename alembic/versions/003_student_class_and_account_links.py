"""link students to classes and student accounts

Revision ID: 003
Revises: 002
"""

from alembic import op
import sqlalchemy as sa

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("students")}
    foreign_keys = {
        (tuple(constraint["constrained_columns"]), constraint["referred_table"])
        for constraint in inspector.get_foreign_keys("students")
    }
    unique_constraints = {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("students")
        if constraint["name"]
    }
    indexes = {
        index["name"] for index in inspector.get_indexes("students") if index["name"]
    }

    with op.batch_alter_table("students") as batch:
        if "class_id" not in columns:
            batch.add_column(sa.Column("class_id", sa.String(length=36), nullable=True))
        if (("class_id",), "classes") not in foreign_keys:
            batch.create_foreign_key(
                "fk_students_class_id_classes", "classes", ["class_id"], ["id"]
            )
        if "user_id" not in columns:
            batch.add_column(sa.Column("user_id", sa.String(length=36), nullable=True))
        if (("user_id",), "users") not in foreign_keys:
            batch.create_foreign_key(
                "fk_students_user_id_users", "users", ["user_id"], ["id"]
            )
        if "uq_student_tenant_user" not in unique_constraints:
            batch.create_unique_constraint(
                "uq_student_tenant_user", ["tenant_id", "user_id"]
            )
        if "ix_students_class_id" not in indexes:
            batch.create_index("ix_students_class_id", ["class_id"], unique=False)

    if not inspector.has_table("attendance_records"):
        op.create_table(
            "attendance_records",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=36), nullable=False),
            sa.Column("student_id", sa.String(length=36), nullable=False),
            sa.Column("class_id", sa.String(length=36), nullable=True),
            sa.Column("attendance_date", sa.String(length=10), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("marked_by", sa.String(length=36), nullable=False),
            sa.Column("note", sa.String(length=500), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
            sa.ForeignKeyConstraint(["student_id"], ["students.id"]),
            sa.ForeignKeyConstraint(["class_id"], ["classes.id"]),
            sa.ForeignKeyConstraint(["marked_by"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "tenant_id",
                "student_id",
                "attendance_date",
                name="uq_student_attendance_day",
            ),
        )
        op.create_index(
            "ix_attendance_records_tenant_id",
            "attendance_records",
            ["tenant_id"],
        )
        op.create_index(
            "ix_attendance_records_student_id",
            "attendance_records",
            ["student_id"],
        )

    bind.execute(
        sa.text(
            """
            UPDATE students
            SET class_id = (
                SELECT classes.id
                FROM classes
                WHERE classes.tenant_id = students.tenant_id
                  AND classes.name = students.class_name
            )
            WHERE students.class_id IS NULL
              AND students.class_name <> ''
              AND (
                  SELECT COUNT(*)
                  FROM classes
                  WHERE classes.tenant_id = students.tenant_id
                    AND classes.name = students.class_name
              ) = 1
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("students")}
    foreign_keys = {
        constraint["name"]
        for constraint in inspector.get_foreign_keys("students")
        if constraint["name"]
    }
    unique_constraints = {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("students")
        if constraint["name"]
    }
    indexes = {
        index["name"] for index in inspector.get_indexes("students") if index["name"]
    }

    with op.batch_alter_table("students") as batch:
        if "ix_students_class_id" in indexes:
            batch.drop_index("ix_students_class_id")
        if "uq_student_tenant_user" in unique_constraints:
            batch.drop_constraint("uq_student_tenant_user", type_="unique")
        if "fk_students_class_id_classes" in foreign_keys:
            batch.drop_constraint("fk_students_class_id_classes", type_="foreignkey")
        if "fk_students_user_id_users" in foreign_keys:
            batch.drop_constraint("fk_students_user_id_users", type_="foreignkey")
        if "class_id" in columns:
            batch.drop_column("class_id")
        if "user_id" in columns:
            batch.drop_column("user_id")
