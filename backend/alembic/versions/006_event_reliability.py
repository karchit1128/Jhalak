"""Keep event photos isolated and persist sync and index progress."""

import sqlalchemy as sa
from alembic import op

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_photos_drive_file_id", table_name="photos")
    op.drop_constraint("photos_drive_file_id_key", "photos", type_="unique")
    op.create_unique_constraint("uq_photos_event_drive_file", "photos", ["event_id", "drive_file_id"])
    op.drop_index("uq_events_active_slug", table_name="events")
    # Preserve the existing live link when an archived event had the same slug.
    op.execute("""
        WITH ranked AS (
          SELECT id, row_number() OVER (
            PARTITION BY slug ORDER BY (status = 'active') DESC, created_at DESC, id
          ) AS position FROM events
        )
        UPDATE events SET slug = 'event-' || replace(events.id::text, '-', '') || '-' || left(events.slug, 61)
        FROM ranked WHERE ranked.id = events.id AND ranked.position > 1
    """)
    op.drop_index("ix_events_slug", table_name="events")
    op.create_index("ix_events_slug", "events", ["slug"], unique=True)
    op.add_column("events", sa.Column("drive_resource_key", sa.String(255)))
    op.add_column("events", sa.Column("include_subfolders", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("events", sa.Column("published", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("events", sa.Column("sync_status", sa.String(20), server_default="idle", nullable=False))
    op.add_column("events", sa.Column("sync_error", sa.Text()))
    op.add_column("events", sa.Column("last_synced_at", sa.DateTime(timezone=True)))
    op.add_column("photos", sa.Column("drive_revision", sa.String(255)))
    op.add_column("photos", sa.Column("drive_file_size", sa.BigInteger()))
    op.add_column("photos", sa.Column("drive_resource_key", sa.String(255)))
    op.add_column("photos", sa.Column("mime_type", sa.String(100)))
    op.add_column("photos", sa.Column("index_error", sa.Text()))
    op.add_column("photos", sa.Column("face_count", sa.Integer()))
    op.add_column("photos", sa.Column("preview_jpeg", sa.LargeBinary()))
    op.execute("UPDATE photos p SET face_count = (SELECT count(*) FROM face_embeddings f WHERE f.photo_id = p.id) WHERE p.processed_at IS NOT NULL OR p.processing_status = 'done'")
    op.execute("UPDATE photos SET processed_at = created_at WHERE processing_status = 'done' AND processed_at IS NULL")
    op.create_table("worker_heartbeat", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False))
    op.execute("ALTER TABLE worker_heartbeat ENABLE ROW LEVEL SECURITY")
    for table in ("photographers", "events", "photos", "face_embeddings", "search_sessions"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    # Refuse an unsafe downgrade once a Drive file appears in multiple events.
    op.create_unique_constraint("photos_drive_file_id_key", "photos", ["drive_file_id"])
    op.create_index("ix_photos_drive_file_id", "photos", ["drive_file_id"])
    op.drop_constraint("uq_photos_event_drive_file", "photos", type_="unique")
    op.drop_table("worker_heartbeat")
    for column in ("preview_jpeg", "face_count", "index_error", "mime_type", "drive_resource_key", "drive_file_size", "drive_revision"):
        op.drop_column("photos", column)
    for column in ("last_synced_at", "sync_error", "sync_status", "published", "include_subfolders", "drive_resource_key"):
        op.drop_column("events", column)
    op.drop_index("ix_events_slug", table_name="events")
    op.create_index("ix_events_slug", "events", ["slug"])
    op.create_index("uq_events_active_slug", "events", ["slug"], unique=True, postgresql_where=sa.text("status = 'active'"))
