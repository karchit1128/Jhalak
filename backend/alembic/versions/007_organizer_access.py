"""Store organizer access grants."""

from alembic import op
import sqlalchemy as sa

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("organizer_access", sa.Column("email", sa.String(255), primary_key=True))


def downgrade() -> None:
    op.drop_table("organizer_access")
