"""add CANCELLED service order status

Revision ID: c3f1a2b4d5e6
Revises: 892398d0906e
Create Date: 2026-12-14 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'c3f1a2b4d5e6'
down_revision: Union[str, None] = '892398d0906e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TYPE order_status ADD VALUE IF NOT EXISTS 'CANCELLED'")


def downgrade() -> None:
    """Downgrade schema.

    PostgreSQL cannot drop a single enum value, so the type is recreated.
    Fails if any service order is still CANCELLED - change or delete those first.
    """
    op.execute("ALTER TYPE order_status RENAME TO order_status_old")
    op.execute("CREATE TYPE order_status AS ENUM ('RECEIVED', 'IN_PROGRESS', 'WAITING_FOR_PARTS', 'READY', 'PICKED_UP')")
    op.execute("ALTER TABLE service_orders ALTER COLUMN status TYPE order_status USING status::text::order_status")
    op.execute("DROP TYPE order_status_old")
