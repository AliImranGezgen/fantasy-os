"""Visual records, decisions and subjects. Jobs and charges reuse runtime tables."""

import sqlalchemy as sa
from alembic import op

revision = "0005_visual"
down_revision = "0004_mobile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "visual_images",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_key", sa.String(50), nullable=False),
        sa.Column("record", sa.JSON(), nullable=False),
        sa.Column("byte_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("decision_hash", sa.String(64)),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "request_key"),
    )
    op.create_table(
        "visual_subjects",
        sa.Column("image_id", sa.String(36), sa.ForeignKey("visual_images.id"), primary_key=True),
        sa.Column("entity_id", sa.String(36), sa.ForeignKey("lore_entities.id"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("visual_subjects")
    op.drop_table("visual_images")
