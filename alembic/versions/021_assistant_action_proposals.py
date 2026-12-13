"""assistant action proposals

Revision ID: 021
Revises: 020
"""

from alembic import op
import sqlalchemy as sa

revision = "021"
down_revision = "020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("assistant_action_proposals"):
        return
    op.create_table(
        "assistant_action_proposals",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("tenants.id"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.String(length=36),
            sa.ForeignKey("conversations.id"),
            nullable=True,
        ),
        sa.Column("action_type", sa.String(length=60), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("provider", sa.String(length=60), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.String(length=40), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("safety_flags", sa.JSON(), nullable=False),
        sa.Column(
            "requested_by",
            sa.String(length=36),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column(
            "reviewed_by",
            sa.String(length=36),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_assistant_action_proposals_tenant_id",
        "assistant_action_proposals",
        ["tenant_id"],
    )
    op.create_index(
        "ix_assistant_action_proposals_action_type",
        "assistant_action_proposals",
        ["action_type"],
    )
    op.create_index(
        "ix_assistant_action_proposals_status",
        "assistant_action_proposals",
        ["status"],
    )
    op.create_index(
        "ix_assistant_action_proposals_requested_by",
        "assistant_action_proposals",
        ["requested_by"],
    )
    op.create_index(
        "ix_assistant_proposal_tenant_status",
        "assistant_action_proposals",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_assistant_proposal_tenant_requester",
        "assistant_action_proposals",
        ["tenant_id", "requested_by"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("assistant_action_proposals"):
        op.drop_table("assistant_action_proposals")
