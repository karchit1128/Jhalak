"""Persist indexing claims and scheduled work in PostgreSQL."""

import sqlalchemy as sa
from alembic import op

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "photos", sa.Column("index_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False)
    )
    op.add_column("photos", sa.Column("index_available_at", sa.DateTime(timezone=True)))
    op.add_column("photos", sa.Column("index_claim_id", sa.Uuid()))
    # Recover uploads left pending or held by the old broker at cutover.
    op.execute(
        "UPDATE photos SET processing_status = 'queued', processed_at = NULL, "
        "index_available_at = CURRENT_TIMESTAMP "
        "WHERE processing_status IN ('pending', 'queued', 'processing')"
    )
    op.create_index(
        "ix_photos_index_queue",
        "photos",
        ["index_available_at", "created_at"],
        postgresql_where=sa.text("processing_status IN ('queued', 'processing')"),
    )
    op.create_table(
        "worker_schedules",
        sa.Column("name", sa.String(50), primary_key=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute("ALTER TABLE worker_schedules ENABLE ROW LEVEL SECURITY")
    op.execute(
        "INSERT INTO worker_schedules (name, next_run_at) VALUES "
        "('drive_sync', CURRENT_TIMESTAMP), ('search_cleanup', CURRENT_TIMESTAMP)"
    )


def downgrade() -> None:
    op.drop_table("worker_schedules")
    op.drop_index("ix_photos_index_queue", table_name="photos")
    # Native work has no corresponding broker message. Make it eligible for a legacy sync.
    op.execute("UPDATE photos SET processing_status = 'pending' WHERE processing_status IN ('queued', 'processing')")
    op.drop_column("photos", "index_claim_id")
    op.drop_column("photos", "index_available_at")
    op.drop_column("photos", "index_attempts")
