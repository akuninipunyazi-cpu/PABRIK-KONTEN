"""Analytics collection jobs and historical snapshots.

Revision ID: 0005_analytics_engine
Revises: 0004_distribution_engine
"""
from alembic import op
import sqlalchemy as sa


revision = "0005_analytics_engine"
down_revision = "0004_distribution_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "analytics_accounts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("account_id", sa.String(240), nullable=False),
        sa.Column("display_name", sa.String(240), nullable=True),
        sa.Column("access_token_ciphertext", sa.Text(), nullable=False),
        sa.Column("refresh_token_ciphertext", sa.Text(), nullable=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("account_metadata", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("platform", "account_id", name="uq_analytics_accounts_platform_account"),
    )
    op.create_index(
        "ix_analytics_accounts_platform_status", "analytics_accounts", ["platform", "status"]
    )
    op.create_table(
        "analytics_collection_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("publication_id", sa.Uuid(as_uuid=True), sa.ForeignKey("publications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_stage", sa.String(12), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(120), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("publication_id", "snapshot_stage", name="uq_analytics_jobs_publication_stage"),
    )
    op.create_index(
        "ix_analytics_jobs_status_due", "analytics_collection_jobs", ["status", "next_attempt_at"]
    )
    op.create_table(
        "analytics_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("publication_id", sa.Uuid(as_uuid=True), sa.ForeignKey("publications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("collection_job_id", sa.Uuid(as_uuid=True), sa.ForeignKey("analytics_collection_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_stage", sa.String(12), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("views", sa.Integer(), nullable=True),
        sa.Column("likes", sa.Integer(), nullable=True),
        sa.Column("comments", sa.Integer(), nullable=True),
        sa.Column("shares", sa.Integer(), nullable=True),
        sa.Column("saves", sa.Integer(), nullable=True),
        sa.Column("watch_time_ms", sa.Integer(), nullable=True),
        sa.Column("average_watch_time_ms", sa.Integer(), nullable=True),
        sa.Column("audience_retention", sa.JSON(), nullable=True),
        sa.Column("engagement_rate_internal", sa.Float(), nullable=True),
        sa.Column("provider_metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("publication_id", "snapshot_stage", name="uq_analytics_snapshots_publication_stage"),
        sa.UniqueConstraint("collection_job_id", name="uq_analytics_snapshots_collection_job"),
    )
    op.create_index("ix_analytics_snapshots_captured", "analytics_snapshots", ["captured_at"])


def downgrade() -> None:
    op.drop_index("ix_analytics_snapshots_captured", table_name="analytics_snapshots")
    op.drop_table("analytics_snapshots")
    op.drop_index("ix_analytics_jobs_status_due", table_name="analytics_collection_jobs")
    op.drop_table("analytics_collection_jobs")
    op.drop_index("ix_analytics_accounts_platform_status", table_name="analytics_accounts")
    op.drop_table("analytics_accounts")
