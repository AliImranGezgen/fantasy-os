from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from app.db import Base


class Vector(UserDefinedType[str]):
    cache_ok = True

    def __init__(self, dimensions: int = 384):
        self.dimensions = dimensions

    def get_col_spec(self, **kw: Any) -> str:
        return "vector(384)"


class Entity(Base):
    __tablename__ = "lore_entities"
    __table_args__ = (UniqueConstraint("owner_id", "path"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    type: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(400), index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    path: Mapped[str] = mapped_column(String(500))
    revision: Mapped[str] = mapped_column(String(36))
    checksum: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    indexed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    search_text: Mapped[str] = mapped_column(Text, deferred=True)
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    generation: Mapped[str] = mapped_column(String(36))
    embedding: Mapped[str | None] = mapped_column(
        Vector().with_variant(Text(), "sqlite"), deferred=True
    )
    retrieval: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    chronology: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    chronology_order: Mapped[int | None] = mapped_column(Integer)


class Alias(Base):
    __tablename__ = "lore_aliases"
    entity_id: Mapped[str] = mapped_column(
        ForeignKey("lore_entities.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(400), primary_key=True)
    original: Mapped[str] = mapped_column(String(200))


class Relation(Base):
    __tablename__ = "lore_relations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    entity_id: Mapped[str] = mapped_column(
        ForeignKey("lore_entities.id", ondelete="CASCADE"), index=True
    )
    target_id: Mapped[str | None] = mapped_column(String(36), index=True)
    target: Mapped[str] = mapped_column(String(500))
    type: Mapped[str] = mapped_column(String(80))
    source_line: Mapped[int] = mapped_column(Integer, default=0)
    fragment: Mapped[str] = mapped_column(Text, default="")
    attachment: Mapped[bool] = mapped_column(Boolean, default=False)


class Source(Base):
    __tablename__ = "lore_sources"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    entity_id: Mapped[str] = mapped_column(
        ForeignKey("lore_entities.id", ondelete="CASCADE"), index=True
    )
    reference: Mapped[str] = mapped_column(String(1000))


class Revision(Base):
    __tablename__ = "lore_revisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    checksum: Mapped[str] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    operation: Mapped[str] = mapped_column(String(30))


class Audit(Base):
    __tablename__ = "lore_audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    request_key: Mapped[str] = mapped_column(String(100))
    entity_id: Mapped[str] = mapped_column(String(36))
    operation: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("owner_id", "request_key"),)


class IndexState(Base):
    __tablename__ = "lore_index_state"
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    generation: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(30))
    scanned: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    errors: Mapped[list[dict[str, str]]] = mapped_column(JSON)


class Conflict(Base):
    __tablename__ = "lore_conflicts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    path: Mapped[str] = mapped_column(String(500))
    code: Mapped[str] = mapped_column(String(60))
    checksum: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("owner_id", "path", "code", "checksum"),)


class Proposal(Base):
    __tablename__ = "lore_proposals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[str] = mapped_column(String(36))
    revision: Mapped[str] = mapped_column(String(36))
    checksum: Mapped[str] = mapped_column(String(64))
    target_id: Mapped[str | None] = mapped_column(String(36))
    target_revision: Mapped[str | None] = mapped_column(String(36))
    target_checksum: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# Alembic reflection must recognize pgvector without a provider SDK.
from sqlalchemy.dialects.postgresql.base import ischema_names  # noqa: E402

ischema_names["vector"] = Vector
