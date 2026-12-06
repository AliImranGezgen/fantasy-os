"""Owner-isolated rebuildable lore metadata and revision records."""

from alembic import op

revision = "0002_lore"
down_revision = "0001_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE lore_audit (
	id VARCHAR(36) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	request_key VARCHAR(100) NOT NULL,
	entity_id VARCHAR(36) NOT NULL,
	operation VARCHAR(30) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (owner_id, request_key),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("CREATE INDEX ix_lore_audit_owner_id ON lore_audit (owner_id)")
    op.execute("""
CREATE TABLE lore_conflicts (
	id VARCHAR(36) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	path VARCHAR(500) NOT NULL,
	code VARCHAR(60) NOT NULL,
	checksum VARCHAR(64) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (owner_id, path, code, checksum),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("CREATE INDEX ix_lore_conflicts_owner_id ON lore_conflicts (owner_id)")
    op.execute("""
CREATE TABLE lore_entities (
	id VARCHAR(36) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	type VARCHAR(80) NOT NULL,
	name VARCHAR(200) NOT NULL,
	normalized_name VARCHAR(400) NOT NULL,
	status VARCHAR(20) NOT NULL,
	path VARCHAR(500) NOT NULL,
	revision VARCHAR(36) NOT NULL,
	checksum VARCHAR(64) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	indexed_at TIMESTAMP WITH TIME ZONE NOT NULL,
	search_text TEXT NOT NULL,
	available BOOLEAN NOT NULL,
	generation VARCHAR(36) NOT NULL,
	embedding vector(384),
	retrieval JSON NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (owner_id, path),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("CREATE INDEX ix_lore_entities_owner_id ON lore_entities (owner_id)")
    op.execute("CREATE INDEX ix_lore_entities_status ON lore_entities (status)")
    op.execute("CREATE INDEX ix_lore_entities_normalized_name ON lore_entities (normalized_name)")
    op.execute("CREATE INDEX ix_lore_entities_type ON lore_entities (type)")
    op.execute("""
CREATE TABLE lore_index_state (
	owner_id VARCHAR(36) NOT NULL,
	generation VARCHAR(36) NOT NULL,
	status VARCHAR(30) NOT NULL,
	scanned INTEGER NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	errors JSON NOT NULL,
	PRIMARY KEY (owner_id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("""
CREATE TABLE lore_proposals (
	id VARCHAR(36) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	action VARCHAR(20) NOT NULL,
	entity_id VARCHAR(36) NOT NULL,
	revision VARCHAR(36) NOT NULL,
	checksum VARCHAR(64) NOT NULL,
	target_id VARCHAR(36),
	target_revision VARCHAR(36),
	target_checksum VARCHAR(64),
	reason VARCHAR(1000) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("CREATE INDEX ix_lore_proposals_owner_id ON lore_proposals (owner_id)")
    op.execute("""
CREATE TABLE lore_revisions (
	id VARCHAR(36) NOT NULL,
	owner_id VARCHAR(36) NOT NULL,
	entity_id VARCHAR(36) NOT NULL,
	checksum VARCHAR(64) NOT NULL,
	path VARCHAR(500) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	operation VARCHAR(30) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(owner_id) REFERENCES users (id)
)

""")
    op.execute("CREATE INDEX ix_lore_revisions_owner_id ON lore_revisions (owner_id)")
    op.execute("CREATE INDEX ix_lore_revisions_entity_id ON lore_revisions (entity_id)")
    op.execute("""
CREATE TABLE lore_aliases (
	entity_id VARCHAR(36) NOT NULL,
	name VARCHAR(400) NOT NULL,
	original VARCHAR(200) NOT NULL,
	PRIMARY KEY (entity_id, name),
	FOREIGN KEY(entity_id) REFERENCES lore_entities (id) ON DELETE CASCADE
)

""")
    op.execute("""
CREATE TABLE lore_relations (
	id VARCHAR(36) NOT NULL,
	entity_id VARCHAR(36) NOT NULL,
	target_id VARCHAR(36),
	target VARCHAR(500) NOT NULL,
	type VARCHAR(80) NOT NULL,
	source_line INTEGER NOT NULL,
	fragment TEXT NOT NULL,
	attachment BOOLEAN NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(entity_id) REFERENCES lore_entities (id) ON DELETE CASCADE
)

""")
    op.execute("CREATE INDEX ix_lore_relations_target_id ON lore_relations (target_id)")
    op.execute("CREATE INDEX ix_lore_relations_entity_id ON lore_relations (entity_id)")
    op.execute("""
CREATE TABLE lore_sources (
	id VARCHAR(36) NOT NULL,
	entity_id VARCHAR(36) NOT NULL,
	reference VARCHAR(1000) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(entity_id) REFERENCES lore_entities (id) ON DELETE CASCADE
)

""")
    op.execute("CREATE INDEX ix_lore_sources_entity_id ON lore_sources (entity_id)")
    op.execute(
        "CREATE INDEX ix_lore_lexical ON lore_entities "
        "USING gin (to_tsvector('simple', search_text))"
    )


def downgrade() -> None:
    op.drop_table("lore_sources")
    op.drop_table("lore_relations")
    op.drop_table("lore_aliases")
    op.drop_table("lore_revisions")
    op.drop_table("lore_proposals")
    op.drop_table("lore_index_state")
    op.drop_table("lore_entities")
    op.drop_table("lore_conflicts")
    op.drop_table("lore_audit")
