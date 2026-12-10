"""parent feedback surveys

Revision ID: 015
Revises: 014
"""

from alembic import op
import sqlalchemy as sa

revision = "015"
down_revision = "014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("feedback_surveys"):
        op.create_table(
            "feedback_surveys",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=36), nullable=False),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "anonymous",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
            sa.Column(
                "status",
                sa.String(length=20),
                nullable=False,
                server_default="draft",
            ),
            sa.Column("created_by", sa.String(length=36), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_feedback_surveys_tenant_id", "feedback_surveys", ["tenant_id"]
        )
        op.create_index(
            "ix_feedback_surveys_created_by", "feedback_surveys", ["created_by"]
        )
        op.create_index(
            "ix_feedback_surveys_status", "feedback_surveys", ["status"]
        )
        op.create_index(
            "ix_feedback_survey_tenant_status",
            "feedback_surveys",
            ["tenant_id", "status"],
        )

    if not inspector.has_table("feedback_responses"):
        op.create_table(
            "feedback_responses",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=36), nullable=False),
            sa.Column("survey_id", sa.String(length=36), nullable=False),
            sa.Column(
                "respondent_user_id", sa.String(length=36), nullable=True
            ),
            sa.Column("respondent_key", sa.String(length=64), nullable=False),
            sa.Column("rating", sa.Integer(), nullable=False),
            sa.Column("comment", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
            sa.ForeignKeyConstraint(["survey_id"], ["feedback_surveys.id"]),
            sa.ForeignKeyConstraint(["respondent_user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "survey_id",
                "respondent_key",
                name="uq_feedback_response_respondent",
            ),
        )
        op.create_index(
            "ix_feedback_responses_tenant_id", "feedback_responses", ["tenant_id"]
        )
        op.create_index(
            "ix_feedback_responses_survey_id", "feedback_responses", ["survey_id"]
        )
        op.create_index(
            "ix_feedback_responses_respondent_user_id",
            "feedback_responses",
            ["respondent_user_id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("feedback_responses"):
        indexes = {
            index["name"]
            for index in inspector.get_indexes("feedback_responses")
            if index["name"]
        }
        for name in (
            "ix_feedback_responses_respondent_user_id",
            "ix_feedback_responses_survey_id",
            "ix_feedback_responses_tenant_id",
        ):
            if name in indexes:
                op.drop_index(name, table_name="feedback_responses")
        op.drop_table("feedback_responses")
    if inspector.has_table("feedback_surveys"):
        indexes = {
            index["name"]
            for index in inspector.get_indexes("feedback_surveys")
            if index["name"]
        }
        for name in (
            "ix_feedback_survey_tenant_status",
            "ix_feedback_surveys_status",
            "ix_feedback_surveys_created_by",
            "ix_feedback_surveys_tenant_id",
        ):
            if name in indexes:
                op.drop_index(name, table_name="feedback_surveys")
        op.drop_table("feedback_surveys")
