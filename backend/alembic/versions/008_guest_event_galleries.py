"""Save joined events and allow organizers to share a browsable gallery."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("gallery_browsing", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table(
        "guest_events",
        sa.Column("user_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("event_id", UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("guest_events")
    op.drop_column("events", "gallery_browsing")
