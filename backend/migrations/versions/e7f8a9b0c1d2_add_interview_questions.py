"""add interview_questions to skill_gap_results

Revision ID: e7f8a9b0c1d2
Revises: c8d1e5f7a2b3
Create Date: 2026-10-19

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e7f8a9b0c1d2'
down_revision: Union[str, Sequence[str], None] = 'c8d1e5f7a2b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'skill_gap_results',
        sa.Column('interview_questions', sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('skill_gap_results', 'interview_questions')
