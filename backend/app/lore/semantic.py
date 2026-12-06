"""Optional bounded embedding adapter; no provider is installed or called by default."""

from typing import Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.lore.document import checksum, normalized, parse
from app.lore.models import Entity

DIMENSIONS = 384


class Embedder(Protocol):
    model: str

    def embed(self, text: str) -> list[float]: ...


def vector_literal(vector: list[float]) -> str:
    import math

    if len(vector) != DIMENSIONS or any(not math.isfinite(v) for v in vector):
        raise ValueError("Invalid embedding dimensions or values")
    return "[" + ",".join(str(v) for v in vector) + "]"


def refresh_embedding(db: Session, entity: Entity, raw: bytes, provider: Embedder | None) -> bool:
    if provider is None or db.get_bind().dialect.name != "postgresql":
        return False
    if checksum(raw) != entity.checksum:
        raise ValueError("Stale embedding source")
    if not 1 <= len(provider.model) <= 100:
        raise ValueError("Invalid embedding model")
    if (
        entity.retrieval.get("embedding_checksum") == entity.checksum
        and entity.retrieval.get("embedding_model") == provider.model
    ):
        return False
    doc = parse(raw)
    # Explicit opt-in adapter receives a bounded excerpt, never the complete vault.
    excerpt = normalized(entity.name + "\n" + doc.body[:2000])
    vector = vector_literal(provider.embed(excerpt))
    db.execute(
        text(
            "UPDATE lore_entities SET embedding = CAST(:vector AS vector) "
            "WHERE id=:id AND owner_id=:owner"
        ),
        {"vector": vector, "id": entity.id, "owner": entity.owner_id},
    )
    entity.retrieval = {
        **entity.retrieval,
        "embedding_checksum": entity.checksum,
        "embedding_model": provider.model,
        "embedding_status": "ready",
    }
    return True


def semantic_ids(
    db: Session,
    owner: str,
    status: str,
    query: str,
    provider: Embedder,
    limit: int = 25,
) -> list[str]:
    if not 1 <= limit <= 100 or len(query) > 200:
        raise ValueError("Search limits exceeded")
    vector = vector_literal(provider.embed(query))
    return list(
        db.scalars(
            text("""SELECT id FROM lore_entities
        WHERE owner_id=:owner AND status=:status AND available=true AND embedding IS NOT NULL
          AND retrieval->>'embedding_checksum'=checksum
          AND retrieval->>'embedding_model'=:model
        ORDER BY embedding <=> CAST(:vector AS vector), id LIMIT :limit"""),
            {
                "owner": owner,
                "status": status,
                "vector": vector,
                "limit": limit,
                "model": provider.model,
            },
        )
    )
