"""Production plans, video renders, and human approvals.

Revision ID: 0003_production_engine
Revises: 0002_content_intelligence
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_production_engine"
down_revision = "0002_content_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "production_plans",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("content_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("script_id", sa.Uuid(as_uuid=True), sa.ForeignKey("scripts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("script_version", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("plan_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("script_id", "version", name="uq_production_plans_script_version"),
    )
    op.create_table(
        "video_renders",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("content_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("script_id", sa.Uuid(as_uuid=True), sa.ForeignKey("scripts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("script_version", sa.Integer(), nullable=False),
        sa.Column("production_plan_id", sa.Uuid(as_uuid=True), sa.ForeignKey("production_plans.id", ondelete="SET NULL"), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("final_storage_key", sa.Text(), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("resolution_width", sa.Integer(), nullable=True),
        sa.Column("resolution_height", sa.Integer(), nullable=True),
        sa.Column("frame_rate", sa.Float(), nullable=True),
        sa.Column("qc_report", sa.JSON(), nullable=False),
        sa.Column("revision_feedback", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("content_id", "version", name="uq_video_renders_content_version"),
    )
    op.create_index("ix_video_renders_status_created", "video_renders", ["status", "created_at"])
    op.create_table(
        "video_approvals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("content_id", sa.Uuid(as_uuid=True), sa.ForeignKey("contents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("render_id", sa.Uuid(as_uuid=True), sa.ForeignKey("video_renders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("render_version", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(40), nullable=False),
        sa.Column("reviewer", sa.String(160), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("submission_key", sa.String(240), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("submission_key", name="uq_video_approvals_submission_key"),
    )
    op.create_index("ix_video_approvals_render_created", "video_approvals", ["render_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_video_approvals_render_created", table_name="video_approvals")
    op.drop_table("video_approvals")
    op.drop_index("ix_video_renders_status_created", table_name="video_renders")
    op.drop_table("video_renders")
    op.drop_table("production_plans")
