"""Keep focused lookup details beside their saved clarification message.

Revision ID: 0005_message_pending_lookup
Revises: 0004_price_history
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0005_message_pending_lookup"
down_revision = "0004_price_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("pending_lookup", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "pending_lookup")
