"""Durable runtime workflows, usage, approvals and LangGraph checkpoints."""

# Frozen PostgresSaver migrations 0..9; no worker-time schema setup.
from alembic import op

revision = "0003_runtime"
down_revision = "0002_lore"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE runtime_cache (
	key VARCHAR(64) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	result JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (key),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("""CREATE INDEX ix_runtime_cache_owner_id ON runtime_cache (owner_id)""")
    op.execute("""
CREATE TABLE runtime_tasks (
	id VARCHAR(36) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	request_key VARCHAR(100) NOT NULL,
	input_hash VARCHAR(64) NOT NULL,
	original TEXT NOT NULL,
	request JSON NOT NULL,
	status VARCHAR(40) NOT NULL,
	state JSON NOT NULL,
	error VARCHAR(100),
	attempts INTEGER NOT NULL,
	budget_micros INTEGER NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (owner_id, request_key),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("""CREATE INDEX ix_runtime_tasks_owner_id ON runtime_tasks (owner_id)""")
    op.execute("""CREATE INDEX ix_runtime_tasks_status ON runtime_tasks (status)""")
    op.execute("""
CREATE TABLE runtime_approvals (
	id VARCHAR(36) NOT NULL,
	task_id VARCHAR(36) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	proposal_hash VARCHAR(64) NOT NULL,
	proposal JSON NOT NULL,
	status VARCHAR(30) NOT NULL,
	decided_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (task_id),
	FOREIGN KEY(task_id) REFERENCES runtime_tasks (id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("""CREATE INDEX ix_runtime_approvals_owner_id ON runtime_approvals (owner_id)""")
    op.execute("""
CREATE TABLE runtime_events (
	id VARCHAR(36) NOT NULL,
	task_id VARCHAR(36) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	kind VARCHAR(60) NOT NULL,
	details JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(task_id) REFERENCES runtime_tasks (id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("""CREATE INDEX ix_runtime_events_task_id ON runtime_events (task_id)""")
    op.execute("""CREATE INDEX ix_runtime_events_owner_id ON runtime_events (owner_id)""")
    op.execute("""
CREATE TABLE runtime_usage (
	id VARCHAR(36) NOT NULL,
	task_id VARCHAR(36) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	role VARCHAR(30) NOT NULL,
	model VARCHAR(200) NOT NULL,
	prompt_version VARCHAR(30) NOT NULL,
	status VARCHAR(30) NOT NULL,
	reserved_micros INTEGER NOT NULL,
	cost_micros INTEGER NOT NULL,
	input_tokens INTEGER NOT NULL,
	output_tokens INTEGER NOT NULL,
	cached_tokens INTEGER NOT NULL,
	provider_response_id VARCHAR(200),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(task_id) REFERENCES runtime_tasks (id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("""CREATE INDEX ix_runtime_usage_task_id ON runtime_usage (task_id)""")
    op.execute("""CREATE INDEX ix_runtime_usage_created_at ON runtime_usage (created_at)""")
    op.execute("""CREATE INDEX ix_runtime_usage_owner_id ON runtime_usage (owner_id)""")
    op.execute("""CREATE TABLE IF NOT EXISTS checkpoint_migrations (
    v INTEGER PRIMARY KEY
);""")
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (0) ON CONFLICT DO NOTHING""")
    op.execute("""CREATE TABLE IF NOT EXISTS checkpoints (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    type TEXT,
    checkpoint JSONB NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}',
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);""")
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (1) ON CONFLICT DO NOTHING""")
    op.execute("""CREATE TABLE IF NOT EXISTS checkpoint_blobs (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL,
    version TEXT NOT NULL,
    type TEXT NOT NULL,
    blob BYTEA,
    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
);""")
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (2) ON CONFLICT DO NOTHING""")
    op.execute("""CREATE TABLE IF NOT EXISTS checkpoint_writes (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    channel TEXT NOT NULL,
    type TEXT,
    blob BYTEA NOT NULL,
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);""")
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (3) ON CONFLICT DO NOTHING""")
    op.execute("""ALTER TABLE checkpoint_blobs ALTER COLUMN blob DROP not null;""")
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (4) ON CONFLICT DO NOTHING""")
    op.execute("""SELECT 1;""")
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (5) ON CONFLICT DO NOTHING""")
    op.execute("""
    CREATE INDEX IF NOT EXISTS checkpoints_thread_id_idx ON checkpoints(thread_id);
    """)
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (6) ON CONFLICT DO NOTHING""")
    op.execute("""
    CREATE INDEX IF NOT EXISTS checkpoint_blobs_thread_id_idx ON checkpoint_blobs(thread_id);
    """)
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (7) ON CONFLICT DO NOTHING""")
    op.execute("""
    CREATE INDEX IF NOT EXISTS checkpoint_writes_thread_id_idx ON checkpoint_writes(thread_id);
    """)
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (8) ON CONFLICT DO NOTHING""")
    op.execute(
        """ALTER TABLE checkpoint_writes ADD COLUMN IF NOT EXISTS
        task_path TEXT NOT NULL DEFAULT '';"""
    )
    op.execute("""INSERT INTO checkpoint_migrations (v) VALUES (9) ON CONFLICT DO NOTHING""")


def downgrade() -> None:
    op.drop_table("checkpoint_writes")
    op.drop_table("checkpoint_blobs")
    op.drop_table("checkpoints")
    op.drop_table("checkpoint_migrations")
    op.drop_table("runtime_usage")
    op.drop_table("runtime_events")
    op.drop_table("runtime_approvals")
    op.drop_table("runtime_tasks")
    op.drop_table("runtime_cache")
