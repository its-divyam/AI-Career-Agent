"""aggregation engine: portal connections, source listings, recommendations

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
Create Date: 2026-12-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6a8'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'job_source_connections',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('provider', sa.String(32), nullable=False),
        sa.Column('status', sa.String(32), nullable=False, server_default='disconnected'),
        sa.Column('scopes', sa.JSON(), nullable=True),
        sa.Column('granted_scopes', sa.JSON(), nullable=True),
        sa.Column('access_token_encrypted', sa.Text(), nullable=True),
        sa.Column('refresh_token_encrypted', sa.Text(), nullable=True),
        sa.Column('token_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('external_account_label', sa.String(), nullable=True),
        sa.Column('authorized_capabilities', sa.JSON(), nullable=True),
        sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('sync_note', sa.String(255), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('user_id', 'provider', name='uq_portal_user_provider'),
    )
    op.create_index('ix_job_source_connections_user_id', 'job_source_connections', ['user_id'])

    op.create_table(
        'job_source_listings',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('job_id', sa.String(), sa.ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source', sa.String(32), nullable=False),
        sa.Column('external_id', sa.String(200), nullable=False),
        sa.Column('url', sa.String(), nullable=True),
        sa.Column('canonical_url', sa.String(), nullable=True),
        sa.Column('company', sa.String(), nullable=True),
        sa.Column('title', sa.String(), nullable=True),
        sa.Column('listing_status', sa.String(16), nullable=False, server_default='active'),
        sa.Column('duplicate_of_source', sa.String(32), nullable=True),
        sa.Column('duplicate_confidence', sa.Float(), nullable=True),
        sa.Column('dedup_reason', sa.String(32), nullable=True),
        sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('source', 'external_id', name='uq_listing_source_external'),
    )
    op.create_index('ix_job_source_listings_job_id', 'job_source_listings', ['job_id'])
    op.create_index('ix_listings_job_source', 'job_source_listings', ['job_id', 'source'])

    op.create_table(
        'job_recommendations',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('job_id', sa.String(), sa.ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('score', sa.Float(), nullable=False, server_default='0'),
        sa.Column('ats_total', sa.Float(), nullable=True),
        sa.Column('algorithm', sa.String(48), nullable=False, server_default='recommendation-1'),
        sa.Column('reasons', sa.JSON(), nullable=True),
        sa.Column('matched_skills', sa.JSON(), nullable=True),
        sa.Column('missing_skills', sa.JSON(), nullable=True),
        sa.Column('warnings', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='active'),
        sa.Column('notified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('user_id', 'job_id', name='uq_recommendation_user_job'),
    )
    op.create_index('ix_job_recommendations_user_id', 'job_recommendations', ['user_id'])
    op.create_index('ix_job_recommendations_job_id', 'job_recommendations', ['job_id'])


def downgrade() -> None:
    op.drop_table('job_recommendations')
    op.drop_table('job_source_listings')
    op.drop_table('job_source_connections')
