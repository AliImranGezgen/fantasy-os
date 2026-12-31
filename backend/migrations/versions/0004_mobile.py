"""Private speech jobs and authored chronology."""

import sqlalchemy as sa
from alembic import op

revision = "0004_mobile"
down_revision = "0003_runtime"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
CREATE TABLE speech_jobs (
    id VARCHAR(36) NOT NULL,
    owner_id VARCHAR(36) NOT NULL,
    request_key VARCHAR(100) NOT NULL,
    checksum VARCHAR(64) NOT NULL,
    audio BYTEA,
    claimed_at TIMESTAMP WITH TIME ZONE,
    duration_ms INTEGER NOT NULL,
    status VARCHAR(30) NOT NULL,
    transcript TEXT,
    error VARCHAR(60),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (owner_id, request_key),
    FOREIGN KEY(owner_id) REFERENCES users (id)
)

"""
    )
    op.execute("CREATE INDEX ix_speech_jobs_owner_id ON speech_jobs (owner_id)")
    op.execute("CREATE INDEX ix_speech_jobs_expires_at ON speech_jobs (expires_at)")
    op.add_column("lore_entities", sa.Column("chronology", sa.JSON(), nullable=True))
    op.add_column("lore_entities", sa.Column("chronology_order", sa.Integer(), nullable=True))
    for field in ("task_id", "input_tokens", "output_tokens", "cached_tokens"):
        op.alter_column("runtime_usage", field, nullable=True)
    op.add_column("runtime_usage", sa.Column("transcription_id", sa.String(36), nullable=True))
    op.add_column("runtime_usage", sa.Column("usage_metadata", sa.JSON(), nullable=True))
    op.create_foreign_key(
        "fk_usage_transcription", "runtime_usage", "speech_jobs", ["transcription_id"], ["id"]
    )
    op.create_index("ix_runtime_usage_transcription_id", "runtime_usage", ["transcription_id"])


def downgrade() -> None:
    op.execute("DELETE FROM runtime_usage WHERE task_id IS NULL")
    op.drop_column("runtime_usage", "transcription_id")
    op.drop_column("runtime_usage", "usage_metadata")
    for field in ("task_id", "input_tokens", "output_tokens", "cached_tokens"):
        op.alter_column("runtime_usage", field, nullable=False)
    op.drop_column("lore_entities", "chronology_order")
    op.drop_column("lore_entities", "chronology")
    op.drop_table("speech_jobs")
