"""TikTok OAuth and publication lifecycle.

Revision ID: 0004_distribution_engine
Revises: 0003_production_engine
"""
from alembic import op
import sqlalchemy as sa


revision = "0004_distribution_engine"
down_revision = "0003_production_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tiktok_accounts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("open_id", sa.String(240), nullable=False, unique=True),
        sa.Column("display_name", sa.String(240), nullable=False),
        sa.Column("username", sa.String(240), nullable=True),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("access_token_ciphertext", sa.Text(), nullable=False),
        sa.Column("refresh_token_ciphertext", sa.Text(), nullable=False),
        sa.Column("access_token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("refresh_token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "tiktok_oauth_states",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.add_column("publications", sa.Column(
        "render_id", sa.Uuid(as_uuid=True),
        sa.ForeignKey("video_renders.id", ondelete="RESTRICT"), nullable=True,
    ))
    op.add_column("publications", sa.Column("render_version", sa.Integer(), nullable=True))
    op.add_column("publications", sa.Column("platform_post_id", sa.String(240), nullable=True))
    op.add_column("publications", sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("publications", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("publications", sa.Column("approved_by", sa.String(160), nullable=True))
    op.add_column("publications", sa.Column("consent_text", sa.Text(), nullable=True))
    op.add_column("publications", sa.Column(
        "metadata_snapshot", sa.JSON(), nullable=False, server_default=sa.text("'{}'"),
    ))
    op.add_column("publications", sa.Column("metadata_fingerprint", sa.String(64), nullable=True))
    op.add_column("publications", sa.Column("idempotency_key", sa.String(240), nullable=True))
    op.add_column("publications", sa.Column("variant_storage_key", sa.Text(), nullable=True))
    op.add_column("publications", sa.Column("upload_url_ciphertext", sa.Text(), nullable=True))
    op.add_column("publications", sa.Column("upload_url_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("publications", sa.Column("upload_chunk_size", sa.Integer(), nullable=True))
    op.add_column("publications", sa.Column(
        "uploaded_bytes", sa.Integer(), nullable=False, server_default="0",
    ))
    op.add_column("publications", sa.Column(
        "status_check_attempts", sa.Integer(), nullable=False, server_default="0",
    ))
    op.add_column("publications", sa.Column("next_status_check_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("publications", sa.Column("last_error_code", sa.String(120), nullable=True))
    op.add_column("publications", sa.Column(
        "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False,
    ))
    op.execute("UPDATE publications SET idempotency_key = 'legacy:' || id::text WHERE idempotency_key IS NULL")
    op.alter_column("publications", "idempotency_key", nullable=False)
    op.create_index(
        "ix_publications_status_schedule", "publications", ["status", "scheduled_at"]
    )
    op.create_index(
        "ix_publications_status_check", "publications", ["status", "next_status_check_at"]
    )
    op.create_unique_constraint(
        "uq_publications_platform_render", "publications", ["platform", "render_id"]
    )
    op.create_unique_constraint(
        "uq_publications_idempotency_key", "publications", ["idempotency_key"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_publications_idempotency_key", "publications", type_="unique")
    op.drop_constraint("uq_publications_platform_render", "publications", type_="unique")
    op.drop_index("ix_publications_status_check", table_name="publications")
    op.drop_index("ix_publications_status_schedule", table_name="publications")
    for column in (
        "updated_at", "last_error_code", "next_status_check_at", "status_check_attempts",
        "uploaded_bytes", "upload_url_expires_at", "upload_url_ciphertext", "variant_storage_key",
        "upload_chunk_size",
        "idempotency_key", "metadata_fingerprint", "metadata_snapshot", "consent_text",
        "approved_by", "approved_at", "scheduled_at", "platform_post_id", "render_version",
        "render_id",
    ):
        op.drop_column("publications", column)
    op.drop_table("tiktok_oauth_states")
    op.drop_table("tiktok_accounts")
