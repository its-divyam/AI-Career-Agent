"""resume intelligence tables: extractions, quality analyses, ats analyses,
recommendations, revisions

Revision ID: a1b2c3d4e5f7
Revises: c3d4e5f6a7b8
Create Date: 2026-12-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f7'
down_revision: Union[str, Sequence[str], None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'resume_extractions',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('resume_id', sa.String(), sa.ForeignKey('resumes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('file_name', sa.String(), nullable=True),
        sa.Column('file_type', sa.String(16), nullable=True),
        sa.Column('extraction_method', sa.String(32), nullable=True),
        sa.Column('page_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('quality', sa.Float(), nullable=False, server_default='0'),
        sa.Column('extracted_text', sa.Text(), nullable=True),
        sa.Column('layout_meta', sa.JSON(), nullable=True),
        sa.Column('warnings', sa.JSON(), nullable=True),
        sa.Column('parser_provider', sa.String(32), nullable=False, server_default='local'),
        sa.Column('status', sa.String(16), nullable=False, server_default='completed'),
        sa.Column('task_id', sa.String(64), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_resume_extractions_resume_id', 'resume_extractions', ['resume_id'])
    op.create_index('ix_resume_extractions_user_id', 'resume_extractions', ['user_id'])

    op.create_table(
        'resume_quality_analyses',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('resume_id', sa.String(), sa.ForeignKey('resumes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('total', sa.Float(), nullable=False, server_default='0'),
        sa.Column('breakdown', sa.JSON(), nullable=True),
        sa.Column('issues', sa.JSON(), nullable=True),
        sa.Column('recommendations', sa.JSON(), nullable=True),
        sa.Column('algorithm', sa.String(48), nullable=False, server_default='resume-quality-1'),
        sa.Column('resume_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_resume_quality_analyses_resume_id', 'resume_quality_analyses', ['resume_id'])
    op.create_index('ix_resume_quality_analyses_user_id', 'resume_quality_analyses', ['user_id'])

    op.create_table(
        'ats_analyses',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('resume_id', sa.String(), sa.ForeignKey('resumes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('job_id', sa.String(), sa.ForeignKey('jobs.id', ondelete='SET NULL'), nullable=True),
        sa.Column('job_title', sa.String(), nullable=True),
        sa.Column('job_description_hash', sa.String(64), nullable=True),
        sa.Column('total', sa.Float(), nullable=False, server_default='0'),
        sa.Column('breakdown', sa.JSON(), nullable=True),
        sa.Column('requirement_matches', sa.JSON(), nullable=True),
        sa.Column('missing_required', sa.JSON(), nullable=True),
        sa.Column('missing_preferred', sa.JSON(), nullable=True),
        sa.Column('warnings', sa.JSON(), nullable=True),
        sa.Column('algorithm', sa.String(48), nullable=False, server_default='ats-compatibility-1'),
        sa.Column('resume_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('llm_used', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_ats_analyses_resume_id', 'ats_analyses', ['resume_id'])
    op.create_index('ix_ats_analyses_user_id', 'ats_analyses', ['user_id'])
    op.create_index('ix_ats_analyses_job_id', 'ats_analyses', ['job_id'])
    op.create_index('ix_ats_analyses_jd_hash', 'ats_analyses', ['job_description_hash'])

    op.create_table(
        'resume_recommendations',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('resume_id', sa.String(), sa.ForeignKey('resumes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('ats_analysis_id', sa.String(), sa.ForeignKey('ats_analyses.id', ondelete='CASCADE'), nullable=True),
        sa.Column('quality_analysis_id', sa.String(), sa.ForeignKey('resume_quality_analyses.id', ondelete='CASCADE'), nullable=True),
        sa.Column('importance', sa.String(16), nullable=False, server_default='medium'),
        sa.Column('issue', sa.Text(), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=True),
        sa.Column('section', sa.String(64), nullable=True),
        sa.Column('resolved', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_resume_recommendations_resume_id', 'resume_recommendations', ['resume_id'])
    op.create_index('ix_resume_recommendations_user_id', 'resume_recommendations', ['user_id'])
    op.create_index('ix_resume_recs_resume_importance', 'resume_recommendations', ['resume_id', 'importance'])

    op.create_table(
        'resume_revisions',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('resume_id', sa.String(), sa.ForeignKey('resumes.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('resume_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('reason', sa.String(32), nullable=False, server_default='user_edit'),
        sa.Column('changes', sa.JSON(), nullable=True),
        sa.Column('snapshot', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_resume_revisions_resume_id', 'resume_revisions', ['resume_id'])
    op.create_index('ix_resume_revisions_user_id', 'resume_revisions', ['user_id'])


def downgrade() -> None:
    op.drop_table('resume_revisions')
    op.drop_table('resume_recommendations')
    op.drop_table('ats_analyses')
    op.drop_table('resume_quality_analyses')
    op.drop_table('resume_extractions')
