from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Image(Base):
    """Immutable provenance plus a single compare-and-set review decision."""

    __tablename__ = "visual_images"
    __table_args__ = (UniqueConstraint("owner_id", "request_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    request_key: Mapped[str] = mapped_column(String(50))
    record: Mapped[dict[str, Any]] = mapped_column(JSON)
    byte_count: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    decision_hash: Mapped[str | None] = mapped_column(String(64))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Subject(Base):
    __tablename__ = "visual_subjects"
    image_id: Mapped[str] = mapped_column(ForeignKey("visual_images.id"), primary_key=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("lore_entities.id"), primary_key=True)
