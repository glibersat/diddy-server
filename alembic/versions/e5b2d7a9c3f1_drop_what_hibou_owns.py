"""drop the schedules, ICS sources, to-do lists, digest and history that Hibou now owns

Back up diddy.db before running this (cp -p diddy.db diddy.db.pre-cleanup-<date>.bak), and only
once Hibou's `owl import-diddy --apply` has read that copy: the rows dropped here are gone.

Revision ID: e5b2d7a9c3f1
Revises: c4d8a1f2e9b7
Create Date: 2026-12-04 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'e5b2d7a9c3f1'
down_revision: Union[str, Sequence[str], None] = 'c4d8a1f2e9b7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_table('todo_items')  # before todo_lists, which it points to
    op.drop_table('todo_lists')
    op.drop_table('ics_sources')
    op.drop_table('daily_schedules')
    # Heart rate and positions only go on to Hibou now, which keeps its own copy.
    op.drop_table('heart_rate_readings')
    op.drop_table('phone_locations')
    with op.batch_alter_table('users') as batch:  # SQLite drops a column by copying the table
        batch.drop_column('digest_time')
        batch.drop_column('digest_enabled')


def downgrade() -> None:
    """Downgrade schema."""
    raise RuntimeError(
        "The dropped schedules, ICS sources, to-do lists and history can't come back: restore the "
        "diddy.db backup taken before this upgrade instead."
    )
