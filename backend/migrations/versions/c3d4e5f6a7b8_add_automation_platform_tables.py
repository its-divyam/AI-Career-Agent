"""add automated job-hunting platform tables and columns

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-30

Additive migration for Phases 1-6: discovery preferences, freshness/dedup
columns, eligibility assessments, daily reports, notifications, resume
variants, application answers and application tracking fields.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- jobs: freshness, attribution, dedup & classification columns ---
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("url", sa.String(), nullable=True))
        batch.add_column(sa.Column("canonical_url", sa.String(), nullable=True))
        batch.add_column(sa.Column("normalized_company", sa.String(), nullable=True))
        batch.add_column(sa.Column("normalized_title", sa.String(), nullable=True))
        batch.add_column(sa.Column("normalized_location", sa.String(), nullable=True))
        batch.add_column(sa.Column("dedup_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("work_mode", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("employment_type", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("domain", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("experience_level", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column(
            "listing_status", sa.String(length=16), nullable=False, server_default="active"
        ))
        batch.add_column(sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("last_source_update_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_jobs_canonical_url", "jobs", ["canonical_url"])
    op.create_index("ix_jobs_normalized_company", "jobs", ["normalized_company"])
    op.create_index("ix_jobs_normalized_title", "jobs", ["normalized_title"])
    op.create_index("ix_jobs_dedup_hash", "jobs", ["dedup_hash"])
    op.create_index("ix_jobs_domain", "jobs", ["domain"])

    # --- job_matches: transparent suitability/eligibility fields ---
    with op.batch_alter_table("job_matches") as batch:
        batch.add_column(sa.Column("suitability_score", sa.Float(), nullable=True))
        batch.add_column(sa.Column("priority_score", sa.Float(), nullable=True))
        batch.add_column(sa.Column("classification", sa.String(length=24), nullable=True))
        batch.add_column(sa.Column("eligibility_status", sa.String(length=24), nullable=True))
        batch.add_column(sa.Column("score_breakdown", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    # --- applications: tracking fields ---
    with op.batch_alter_table("applications") as batch:
        batch.add_column(sa.Column("job_url", sa.String(), nullable=True))
        batch.add_column(sa.Column("notes", sa.Text(), nullable=True))
        batch.add_column(sa.Column("recruiter_name", sa.String(), nullable=True))
        batch.add_column(sa.Column("recruiter_email", sa.String(), nullable=True))
        batch.add_column(sa.Column("recruiter_phone", sa.String(), nullable=True))
        batch.add_column(sa.Column("interview_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("follow_up_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("rejection_reason", sa.Text(), nullable=True))

    # --- user_job_preferences ---
    op.create_table(
        "user_job_preferences",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("preferred_titles", sa.JSON(), nullable=True),
        sa.Column("domains", sa.JSON(), nullable=True),
        sa.Column("skills", sa.JSON(), nullable=True),
        sa.Column("locations", sa.JSON(), nullable=True),
        sa.Column("work_modes", sa.JSON(), nullable=True),
        sa.Column("employment_types", sa.JSON(), nullable=True),
        sa.Column("experience_levels", sa.JSON(), nullable=True),
        sa.Column("salary_min", sa.Float(), nullable=True),
        sa.Column("salary_max", sa.Float(), nullable=True),
        sa.Column("salary_currency", sa.String(length=8), nullable=True),
        sa.Column("excluded_companies", sa.JSON(), nullable=True),
        sa.Column("excluded_keywords", sa.JSON(), nullable=True),
        sa.Column("enabled_sources", sa.JSON(), nullable=True),
        sa.Column("freshness_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("prioritize_recent", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("candidate_location", sa.String(), nullable=True),
        sa.Column("work_authorization", sa.String(), nullable=True),
        sa.Column("requires_sponsorship", sa.Boolean(), nullable=True),
        sa.Column("willing_to_relocate", sa.Boolean(), nullable=True),
        sa.Column("availability", sa.String(), nullable=True),
        sa.Column("salary_expectation", sa.String(), nullable=True),
        sa.Column("notify_excellent_matches", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("notify_strong_matches", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("notify_pending_reviews", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("notify_deadlines", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("notify_source_failures", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("auto_discovery_enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_user_job_preferences_user"),
    )
    op.create_index("ix_user_job_preferences_user_id", "user_job_preferences", ["user_id"])

    # --- user_job_states ---
    op.create_table(
        "user_job_states",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("job_id", sa.String(), nullable=False),
        sa.Column("is_saved", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_excluded", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "job_id", name="uq_user_job_state"),
    )
    op.create_index("ix_user_job_states_user_id", "user_job_states", ["user_id"])
    op.create_index("ix_user_job_states_job_id", "user_job_states", ["job_id"])

    # --- discovery_runs ---
    op.create_table(
        "discovery_runs",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("run_key", sa.String(length=128), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stats", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_key", name="uq_discovery_runs_run_key"),
    )
    op.create_index("ix_discovery_runs_run_key", "discovery_runs", ["run_key"], unique=True)
    op.create_index("ix_discovery_runs_user_id", "discovery_runs", ["user_id"])

    # --- job_source_runs ---
    op.create_table(
        "job_source_runs",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("discovery_run_id", sa.String(), nullable=True),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("jobs_fetched", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("jobs_normalized", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("jobs_inserted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("jobs_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("jobs_duplicates", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("jobs_rejected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rate_limited", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["discovery_run_id"], ["discovery_runs.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_job_source_runs_discovery_run_id", "job_source_runs", ["discovery_run_id"])
    op.create_index("ix_job_source_runs_user_id", "job_source_runs", ["user_id"])
    op.create_index("ix_job_source_runs_source", "job_source_runs", ["source"])

    # --- job_eligibilities ---
    op.create_table(
        "job_eligibilities",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("job_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("criteria", sa.JSON(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "job_id", name="uq_job_eligibility_user_job"),
    )
    op.create_index("ix_job_eligibilities_user_id", "job_eligibilities", ["user_id"])
    op.create_index("ix_job_eligibilities_job_id", "job_eligibilities", ["job_id"])

    # --- notifications ---
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("link", sa.String(), nullable=True),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="info"),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("dedupe_key", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "dedupe_key", name="uq_notification_dedupe"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])

    # --- daily_reports ---
    op.create_table(
        "daily_reports",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("markdown", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "report_date", name="uq_daily_report_user_date"),
    )
    op.create_index("ix_daily_reports_user_id", "daily_reports", ["user_id"])

    # --- resume_variants ---
    op.create_table(
        "resume_variants",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("resume_id", sa.String(), nullable=False),
        sa.Column("resume_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("job_id", sa.String(), nullable=False),
        sa.Column("application_id", sa.String(), nullable=True),
        sa.Column("target_title", sa.String(), nullable=True),
        sa.Column("target_company", sa.String(), nullable=True),
        sa.Column("tailored_data", sa.JSON(), nullable=True),
        sa.Column("tailoring_decisions", sa.JSON(), nullable=True),
        sa.Column("verification", sa.JSON(), nullable=True),
        sa.Column("generation_method", sa.String(length=16), nullable=False, server_default="template"),
        sa.Column("pdf_path", sa.String(), nullable=True),
        sa.Column("docx_path", sa.String(), nullable=True),
        sa.Column("approval_status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"]),
        sa.ForeignKeyConstraint(["resume_id"], ["resumes.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_resume_variants_user_id", "resume_variants", ["user_id"])
    op.create_index("ix_resume_variants_resume_id", "resume_variants", ["resume_id"])
    op.create_index("ix_resume_variants_job_id", "resume_variants", ["job_id"])
    op.create_index("ix_resume_variants_application_id", "resume_variants", ["application_id"])

    # --- application_answers ---
    op.create_table(
        "application_answers",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("application_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("question_key", sa.String(length=64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("generated_answer", sa.Text(), nullable=True),
        sa.Column("edited_answer", sa.Text(), nullable=True),
        sa.Column("is_user_edited", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="verified"),
        sa.Column("verification_notes", sa.JSON(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["application_id"], ["applications.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("application_id", "question_key", name="uq_application_answer_question"),
    )
    op.create_index("ix_application_answers_application_id", "application_answers", ["application_id"])
    op.create_index("ix_application_answers_user_id", "application_answers", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_application_answers_user_id", table_name="application_answers")
    op.drop_index("ix_application_answers_application_id", table_name="application_answers")
    op.drop_table("application_answers")
    op.drop_index("ix_resume_variants_application_id", table_name="resume_variants")
    op.drop_index("ix_resume_variants_job_id", table_name="resume_variants")
    op.drop_index("ix_resume_variants_resume_id", table_name="resume_variants")
    op.drop_index("ix_resume_variants_user_id", table_name="resume_variants")
    op.drop_table("resume_variants")
    op.drop_index("ix_daily_reports_user_id", table_name="daily_reports")
    op.drop_table("daily_reports")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_job_eligibilities_job_id", table_name="job_eligibilities")
    op.drop_index("ix_job_eligibilities_user_id", table_name="job_eligibilities")
    op.drop_table("job_eligibilities")
    op.drop_index("ix_job_source_runs_source", table_name="job_source_runs")
    op.drop_index("ix_job_source_runs_user_id", table_name="job_source_runs")
    op.drop_index("ix_job_source_runs_discovery_run_id", table_name="job_source_runs")
    op.drop_table("job_source_runs")
    op.drop_index("ix_discovery_runs_user_id", table_name="discovery_runs")
    op.drop_index("ix_discovery_runs_run_key", table_name="discovery_runs")
    op.drop_table("discovery_runs")
    op.drop_index("ix_user_job_states_job_id", table_name="user_job_states")
    op.drop_index("ix_user_job_states_user_id", table_name="user_job_states")
    op.drop_table("user_job_states")
    op.drop_index("ix_user_job_preferences_user_id", table_name="user_job_preferences")
    op.drop_table("user_job_preferences")

    with op.batch_alter_table("applications") as batch:
        batch.drop_column("rejection_reason")
        batch.drop_column("follow_up_at")
        batch.drop_column("interview_at")
        batch.drop_column("recruiter_phone")
        batch.drop_column("recruiter_email")
        batch.drop_column("recruiter_name")
        batch.drop_column("notes")
        batch.drop_column("job_url")
    with op.batch_alter_table("job_matches") as batch:
        batch.drop_column("updated_at")
        batch.drop_column("evaluated_at")
        batch.drop_column("score_breakdown")
        batch.drop_column("eligibility_status")
        batch.drop_column("classification")
        batch.drop_column("priority_score")
        batch.drop_column("suitability_score")
    op.drop_index("ix_jobs_domain", table_name="jobs")
    op.drop_index("ix_jobs_dedup_hash", table_name="jobs")
    op.drop_index("ix_jobs_normalized_title", table_name="jobs")
    op.drop_index("ix_jobs_normalized_company", table_name="jobs")
    op.drop_index("ix_jobs_canonical_url", table_name="jobs")
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("updated_at")
        batch.drop_column("last_source_update_at")
        batch.drop_column("last_checked_at")
        batch.drop_column("listing_status")
        batch.drop_column("expires_at")
        batch.drop_column("experience_level")
        batch.drop_column("domain")
        batch.drop_column("employment_type")
        batch.drop_column("work_mode")
        batch.drop_column("dedup_hash")
        batch.drop_column("normalized_location")
        batch.drop_column("normalized_title")
        batch.drop_column("normalized_company")
        batch.drop_column("canonical_url")
        batch.drop_column("url")
