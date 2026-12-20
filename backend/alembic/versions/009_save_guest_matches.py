"""Keep photo match references with the guest search that produced them."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("search_sessions", sa.Column("guest_user_id", UUID(as_uuid=True), nullable=True))
    op.add_column("search_sessions", sa.Column("matched_photos", JSONB(), nullable=True))
    op.create_index("ix_search_sessions_guest_event", "search_sessions", ["guest_user_id", "event_id", "searched_at"])


def downgrade() -> None:
    op.drop_index("ix_search_sessions_guest_event", table_name="search_sessions")
    op.drop_column("search_sessions", "matched_photos")
    op.drop_column("search_sessions", "guest_user_id")
