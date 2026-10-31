"""add progress_reports

Revision ID: c8d1e5f7a2b3
Revises: a4f4540d1f2e
Create Date: 2026-10-19

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c8d1e5f7a2b3'
down_revision: Union[str, Sequence[str], None] = 'a4f4540d1f2e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'progress_reports',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('user_id', sa.String(), nullable=False),
        sa.Column('week_start', sa.Date(), nullable=False),
        sa.Column('metrics', sa.JSON(), nullable=True),
        sa.Column('markdown', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'week_start', name='uq_progress_report_user_week'),
    )


def downgrade() -> None:
    op.drop_table('progress_reports')
