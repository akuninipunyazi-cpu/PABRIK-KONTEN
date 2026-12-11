"""Version outbox contracts for Main Graph orchestration.

Revision ID: 0007_phase7_integration
Revises: 0006_learning_engine
"""
from alembic import op
import sqlalchemy as sa


revision = "0007_phase7_integration"
down_revision = "0006_learning_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "outbox_events",
        sa.Column("schema_version", sa.Integer(), server_default="1", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_outbox_events_schema_version_positive"),
        "outbox_events",
        "schema_version > 0",
    )
    op.add_column("agent_runs", sa.Column("input_tokens", sa.Integer(), nullable=True))
    op.add_column("agent_runs", sa.Column("output_tokens", sa.Integer(), nullable=True))
    op.add_column("agent_runs", sa.Column("estimated_cost_usd", sa.Float(), nullable=True))
    op.add_column("agent_runs", sa.Column("duration_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_outbox_events_schema_version_positive"), "outbox_events", type_="check"
    )
    op.drop_column("agent_runs", "duration_ms")
    op.drop_column("agent_runs", "estimated_cost_usd")
    op.drop_column("agent_runs", "output_tokens")
    op.drop_column("agent_runs", "input_tokens")
    op.drop_column("outbox_events", "schema_version")
