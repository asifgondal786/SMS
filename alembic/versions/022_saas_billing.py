"""SaaS plans, subscriptions and manual billing

Revision ID: 022
Revises: 021
"""

from alembic import op
import sqlalchemy as sa

revision = "022"
down_revision = "021"
branch_labels = None
depends_on = None

DEFAULT_PLANS = (
    {
        "code": "free",
        "name": "Free",
        "description": "Starter limits for small schools.",
        "price_cents": 0,
        "currency": "USD",
        "interval": "none",
        "max_students": 100,
        "max_staff": 15,
        "sort_order": 0,
        "features": ["dashboard", "attendance", "announcements"],
    },
    {
        "code": "starter",
        "name": "Starter",
        "description": "Growing schools with finance and assistant access.",
        "price_cents": 4900,
        "currency": "USD",
        "interval": "month",
        "max_students": 500,
        "max_staff": 60,
        "sort_order": 1,
        "features": [
            "dashboard",
            "attendance",
            "announcements",
            "finance",
            "assistant",
        ],
    },
    {
        "code": "growth",
        "name": "Growth",
        "description": "Large schools that need higher limits.",
        "price_cents": 9900,
        "currency": "USD",
        "interval": "month",
        "max_students": 2000,
        "max_staff": 250,
        "sort_order": 2,
        "features": [
            "dashboard",
            "attendance",
            "announcements",
            "finance",
            "assistant",
            "analytics",
        ],
    },
)


def _seed_plans(bind) -> None:
    existing = {
        row[0]
        for row in bind.execute(sa.text("select code from subscription_plans"))
    }
    table = sa.table(
        "subscription_plans",
        sa.column("id", sa.String),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("price_cents", sa.Integer),
        sa.column("currency", sa.String),
        sa.column("interval", sa.String),
        sa.column("max_students", sa.Integer),
        sa.column("max_staff", sa.Integer),
        sa.column("features", sa.JSON),
        sa.column("is_active", sa.Boolean),
        sa.column("sort_order", sa.Integer),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    rows = []
    stamp = __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc
    )
    for item in DEFAULT_PLANS:
        if item["code"] in existing:
            continue
        row = dict(item)
        row["id"] = str(__import__("uuid").uuid4())
        row["is_active"] = True
        row["created_at"] = stamp
        row["updated_at"] = stamp
        rows.append(row)
    if rows:
        op.bulk_insert(table, rows)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("subscription_plans"):
        op.create_table(
            "subscription_plans",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("code", sa.String(length=40), nullable=False, unique=True),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("price_cents", sa.Integer(), nullable=False),
            sa.Column("currency", sa.String(length=3), nullable=False),
            sa.Column("interval", sa.String(length=20), nullable=False),
            sa.Column("max_students", sa.Integer(), nullable=True),
            sa.Column("max_staff", sa.Integer(), nullable=True),
            sa.Column("features", sa.JSON(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_subscription_plans_code", "subscription_plans", ["code"]
        )
        op.create_index(
            "ix_subscription_plans_is_active", "subscription_plans", ["is_active"]
        )

    if not inspector.has_table("tenant_subscriptions"):
        op.create_table(
            "tenant_subscriptions",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "plan_id",
                sa.String(length=36),
                sa.ForeignKey("subscription_plans.id"),
                nullable=False,
            ),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("provider", sa.String(length=40), nullable=False),
            sa.Column("external_ref", sa.String(length=120), nullable=False),
            sa.Column(
                "current_period_start", sa.DateTime(timezone=True), nullable=True
            ),
            sa.Column(
                "current_period_end", sa.DateTime(timezone=True), nullable=True
            ),
            sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("cancel_at_period_end", sa.Boolean(), nullable=False),
            sa.Column(
                "created_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("tenant_id", name="uq_subscription_tenant"),
        )
        op.create_index(
            "ix_tenant_subscriptions_tenant_id",
            "tenant_subscriptions",
            ["tenant_id"],
        )
        op.create_index(
            "ix_tenant_subscriptions_plan_id",
            "tenant_subscriptions",
            ["plan_id"],
        )
        op.create_index(
            "ix_tenant_subscriptions_status",
            "tenant_subscriptions",
            ["status"],
        )
        op.create_index(
            "ix_subscription_status_tenant",
            "tenant_subscriptions",
            ["status", "tenant_id"],
        )

    if not inspector.has_table("billing_invoices"):
        op.create_table(
            "billing_invoices",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "subscription_id",
                sa.String(length=36),
                sa.ForeignKey("tenant_subscriptions.id"),
                nullable=True,
            ),
            sa.Column("number", sa.String(length=40), nullable=False),
            sa.Column("amount_cents", sa.Integer(), nullable=False),
            sa.Column("currency", sa.String(length=3), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
            sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
            sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
            sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_by",
                sa.String(length=36),
                sa.ForeignKey("users.id"),
                nullable=True,
            ),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "tenant_id", "number", name="uq_billing_invoice_number"
            ),
        )
        op.create_index(
            "ix_billing_invoices_tenant_id", "billing_invoices", ["tenant_id"]
        )
        op.create_index(
            "ix_billing_invoices_status", "billing_invoices", ["status"]
        )
        op.create_index(
            "ix_billing_invoice_tenant_status",
            "billing_invoices",
            ["tenant_id", "status"],
        )

    if not inspector.has_table("billing_events"):
        op.create_table(
            "billing_events",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "tenant_id",
                sa.String(length=36),
                sa.ForeignKey("tenants.id"),
                nullable=False,
            ),
            sa.Column(
                "subscription_id",
                sa.String(length=36),
                sa.ForeignKey("tenant_subscriptions.id"),
                nullable=True,
            ),
            sa.Column("event_type", sa.String(length=60), nullable=False),
            sa.Column("provider", sa.String(length=40), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_billing_events_tenant_id", "billing_events", ["tenant_id"]
        )
        op.create_index(
            "ix_billing_events_event_type", "billing_events", ["event_type"]
        )
        op.create_index(
            "ix_billing_event_tenant_created",
            "billing_events",
            ["tenant_id", "created_at"],
        )

    _seed_plans(bind)


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    for table in (
        "billing_events",
        "billing_invoices",
        "tenant_subscriptions",
        "subscription_plans",
    ):
        if inspector.has_table(table):
            op.drop_table(table)
