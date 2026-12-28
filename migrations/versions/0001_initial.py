"""Initial schema: runs, checkpoints, events, gates, audit_log, idempotency_keys.

Mirrors the SQLite/WAL store schema (ADR-0001/0008/0009). Dialect-neutral types
so the same migration applies to Postgres when a server is available.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runs",
        sa.Column("run_id", sa.Text(), primary_key=True),
        sa.Column("workflow_id", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.Text(), nullable=False, server_default="created"),
        sa.Column("nodes_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
    )
    op.create_table(
        "checkpoints",
        sa.Column("run_id", sa.Text(), primary_key=True),
        sa.Column("step_id", sa.Text(), primary_key=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("output_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ts", sa.Float(), nullable=False),
    )
    op.create_table(
        "events",
        sa.Column("run_id", sa.Text(), primary_key=True),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("step_id", sa.Text()),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("ts", sa.Float(), nullable=False),
    )
    op.create_table(
        "gates",
        sa.Column("run_id", sa.Text(), primary_key=True),
        sa.Column("step_id", sa.Text(), primary_key=True),
        sa.Column("token", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("decision", sa.Text()),
        sa.Column("actor", sa.Text()),
        sa.Column("expires_at", sa.Float()),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("decided_at", sa.Float()),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("step_id", sa.Text(), nullable=False),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, server_default=""),
        sa.Column("payload_hash", sa.Text(), nullable=False, server_default=""),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("ts", sa.Float(), nullable=False),
    )
    op.create_table(
        "idempotency_keys",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("workflow_id", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.Float(), nullable=False),
    )
    op.create_index("idx_events_run_seq", "events", ["run_id", "seq"])
    op.create_index("idx_audit_run", "audit_log", ["run_id", "id"])


def downgrade() -> None:
    op.drop_index("idx_audit_run", table_name="audit_log")
    op.drop_index("idx_events_run_seq", table_name="events")
    op.drop_table("idempotency_keys")
    op.drop_table("audit_log")
    op.drop_table("gates")
    op.drop_table("events")
    op.drop_table("checkpoints")
    op.drop_table("runs")
