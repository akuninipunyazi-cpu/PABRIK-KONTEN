"""Content intelligence artifacts, audit runs, and human approvals.

Revision ID: 0002_content_intelligence
Revises: 0001_core_foundation
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_content_intelligence"
down_revision = "0001_core_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_briefs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("content_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("content_id", "version", name="uq_research_briefs_content_version"),
    )

    op.create_table(
        "research_sources",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("content_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("research_brief_id", sa.Uuid(as_uuid=True), sa.ForeignKey("research_briefs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("publisher", sa.String(240), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.UniqueConstraint("research_brief_id", "url", name="uq_research_sources_brief_url"),
    )
    op.create_index("ix_research_sources_content", "research_sources", ["content_id"])

    op.create_table(
        "content_strategies",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("content_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("research_brief_id", sa.Uuid(as_uuid=True), sa.ForeignKey("research_briefs.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("content_id", "version", name="uq_content_strategies_content_version"),
    )

    op.add_column("scripts", sa.Column("structured_content", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("scripts", sa.Column("qc_report", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("scripts", sa.Column("research_brief_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("scripts", sa.Column("strategy_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_scripts_research_brief", "scripts", "research_briefs", ["research_brief_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_scripts_strategy", "scripts", "content_strategies", ["strategy_id"], ["id"], ondelete="SET NULL")

    op.create_table(
        "approvals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("content_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("script_id", sa.Uuid(as_uuid=True), sa.ForeignKey("scripts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("script_version", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(40), nullable=False),
        sa.Column("reviewer", sa.String(160), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("submission_key", sa.String(240), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("submission_key", name="uq_approvals_submission_key"),
    )
    op.create_index("ix_approvals_content_created", "approvals", ["content_id", "created_at"])

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("workflow_id", sa.Uuid(as_uuid=True), sa.ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_name", sa.String(80), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("input_fingerprint", sa.String(64), nullable=True),
        sa.Column("output_metadata", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(120), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agent_runs_workflow_created", "agent_runs", ["workflow_id", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_agent_runs_workflow_created", table_name="agent_runs")
    op.drop_table("agent_runs")
    op.drop_index("ix_approvals_content_created", table_name="approvals")
    op.drop_table("approvals")
    op.drop_constraint("fk_scripts_strategy", "scripts", type_="foreignkey")
    op.drop_constraint("fk_scripts_research_brief", "scripts", type_="foreignkey")
    op.drop_column("scripts", "strategy_id")
    op.drop_column("scripts", "research_brief_id")
    op.drop_column("scripts", "qc_report")
    op.drop_column("scripts", "structured_content")
    op.drop_table("content_strategies")
    op.drop_index("ix_research_sources_content", table_name="research_sources")
    op.drop_table("research_sources")
    op.drop_table("research_briefs")
