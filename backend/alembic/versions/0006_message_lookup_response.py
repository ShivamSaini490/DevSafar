"""Keep transport lookup actions beside their saved chat reply.

Revision ID: 0006_message_lookup_response
Revises: 0005_message_pending_lookup
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0006_message_lookup_response"
down_revision = "0005_message_pending_lookup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("lookup_response", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "lookup_response")
