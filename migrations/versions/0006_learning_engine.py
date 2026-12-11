"""Learning runs, historical insights, and human-reviewed recommendations.

Revision ID: 0006_learning_engine
Revises: 0005_analytics_engine
"""
from alembic import op
import sqlalchemy as sa


revision = "0006_learning_engine"
down_revision = "0005_analytics_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "learning_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("requested_by", sa.String(80), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("eligible_by_platform", sa.JSON(), nullable=False),
        sa.Column("excluded_by_platform", sa.JSON(), nullable=False),
        sa.Column("result_summary", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(120), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("idempotency_key", name="uq_learning_runs_idempotency_key"),
    )
    op.create_index("ix_learning_runs_status_created", "learning_runs", ["status", "created_at"])

    op.create_table(
        "learning_insights",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), sa.ForeignKey("learning_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("analysis_period", sa.String(80), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("category", sa.String(160), nullable=True),
        sa.Column("insight_type", sa.String(80), nullable=False),
        sa.Column("insight", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("recommendation", sa.Text(), nullable=True),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("source_publication_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_learning_insights_run_platform", "learning_insights", ["run_id", "platform"])
    op.create_index("ix_learning_insights_created", "learning_insights", ["created_at"])

    op.create_table(
        "learning_recommendations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), sa.ForeignKey("learning_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("category", sa.String(160), nullable=False),
        sa.Column("content_format", sa.String(80), nullable=True),
        sa.Column("suggested_idea", sa.Text(), nullable=False),
        sa.Column("target_audience", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        sa.Column("analysis_period", sa.String(80), nullable=False),
        sa.Column("model_version", sa.String(120), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("caveats", sa.Text(), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("reviewer", sa.String(160), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_learning_recommendations_decision_created",
        "learning_recommendations", ["decision", "created_at"],
    )
    op.create_index("ix_learning_recommendations_run", "learning_recommendations", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_learning_recommendations_run", table_name="learning_recommendations")
    op.drop_index("ix_learning_recommendations_decision_created", table_name="learning_recommendations")
    op.drop_table("learning_recommendations")
    op.drop_index("ix_learning_insights_created", table_name="learning_insights")
    op.drop_index("ix_learning_insights_run_platform", table_name="learning_insights")
    op.drop_table("learning_insights")
    op.drop_index("ix_learning_runs_status_created", table_name="learning_runs")
    op.drop_table("learning_runs")
