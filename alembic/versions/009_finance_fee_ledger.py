"""finance and fee ledger

Revision ID: 009
Revises: 008
"""

from alembic import op
import sqlalchemy as sa

revision = "009"
down_revision = "008"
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

    if not _table_exists(inspector, "fee_structures"):
        op.create_table(
            "fee_structures",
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
            sa.Column("amount", sa.Integer(), nullable=False),
            sa.Column(
                "currency",
                sa.String(length=3),
                nullable=False,
                server_default="PKR",
            ),
            sa.Column(
                "frequency",
                sa.String(length=20),
                nullable=False,
                server_default="one_time",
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
        )
    _create_indexes(
        inspector,
        "fee_structures",
        {
            "ix_fee_structures_tenant_id": ["tenant_id"],
            "ix_fee_structures_class_id": ["class_id"],
            "ix_fee_structures_status": ["status"],
            "ix_fee_structures_created_by": ["created_by"],
            "ix_fee_structure_tenant_class": ["tenant_id", "class_id"],
            "ix_fee_structure_tenant_status": ["tenant_id", "status"],
        },
    )

    if not _table_exists(inspector, "invoices"):
        op.create_table(
            "invoices",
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
                "fee_structure_id",
                sa.String(length=36),
                sa.ForeignKey("fee_structures.id"),
                nullable=True,
            ),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column(
                "period_label",
                sa.String(length=40),
                nullable=False,
                server_default="",
            ),
            sa.Column("amount", sa.Integer(), nullable=False),
            sa.Column(
                "currency",
                sa.String(length=3),
                nullable=False,
                server_default="PKR",
            ),
            sa.Column("due_date", sa.String(length=10), nullable=False),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="unpaid",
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
                "student_id",
                "fee_structure_id",
                "period_label",
                name="uq_invoice_student_structure_period",
            ),
        )
    _create_indexes(
        inspector,
        "invoices",
        {
            "ix_invoices_tenant_id": ["tenant_id"],
            "ix_invoices_student_id": ["student_id"],
            "ix_invoices_fee_structure_id": ["fee_structure_id"],
            "ix_invoices_status": ["status"],
            "ix_invoices_created_by": ["created_by"],
            "ix_invoice_tenant_student": ["tenant_id", "student_id"],
            "ix_invoice_tenant_status": ["tenant_id", "status"],
            "ix_invoice_tenant_due": ["tenant_id", "due_date"],
        },
    )

    if not _table_exists(inspector, "payments"):
        op.create_table(
            "payments",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "invoice_id",
                sa.String(length=36),
                sa.ForeignKey("invoices.id"),
                nullable=False,
            ),
            sa.Column(
                "student_id",
                sa.String(length=36),
                sa.ForeignKey("students.id"),
                nullable=False,
            ),
            sa.Column("amount", sa.Integer(), nullable=False),
            sa.Column(
                "currency",
                sa.String(length=3),
                nullable=False,
                server_default="PKR",
            ),
            sa.Column(
                "method",
                sa.String(length=20),
                nullable=False,
                server_default="cash",
            ),
            sa.Column(
                "reference",
                sa.String(length=120),
                nullable=False,
                server_default="",
            ),
            sa.Column("note", sa.Text(), nullable=False, server_default=""),
            sa.Column("receipt_number", sa.String(length=40), nullable=False),
            sa.Column(
                "received_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column(
                "paid_at",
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
            sa.UniqueConstraint(
                "tenant_id",
                "receipt_number",
                name="uq_payment_receipt",
            ),
        )
    _create_indexes(
        inspector,
        "payments",
        {
            "ix_payments_tenant_id": ["tenant_id"],
            "ix_payments_invoice_id": ["invoice_id"],
            "ix_payments_student_id": ["student_id"],
            "ix_payments_received_by": ["received_by"],
            "ix_payments_paid_at": ["paid_at"],
            "ix_payment_tenant_invoice": ["tenant_id", "invoice_id"],
            "ix_payment_tenant_student": ["tenant_id", "student_id"],
            "ix_payment_tenant_paid_at": ["tenant_id", "paid_at"],
        },
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in ("payments", "invoices", "fee_structures"):
        if _table_exists(inspector, table):
            op.drop_table(table)
