from __future__ import annotations

import hmac
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.lore.document import TYPES, LoreError, Metadata, checksum
from app.lore.models import Conflict, Entity, IndexState, Relation, Revision
from app.lore.service import LoreService, now
from app.security import csrf_token

router = APIRouter(prefix="/api/v1", tags=["lore"])


def service(request: Request) -> Any:
    # Lazy import avoids changing Phase 1's public dependency overrides.
    from app.main import db_session

    for db in db_session():
        yield from authenticated_service(request, db)


def authenticated_service(request: Request, db: Any) -> Any:
    from app.main import current_session, require_origin

    try:
        _, user, token = current_session(request, db)
        if request.method not in {"GET", "HEAD"}:
            require_origin(request)
            if not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""), csrf_token(token)):
                raise HTTPException(403, "Güvenlik doğrulaması başarısız.")
        yield LoreService(db, user.id)
    finally:
        db.rollback()


Service = Annotated[LoreService, Depends(service)]
Status = Literal["canon", "draft", "proposed", "deprecated"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: str = Field(min_length=8, max_length=100)


class Create(Input):
    markdown: str = Field(max_length=524288)
    path: str | None = Field(default=None, max_length=500)
    approve_canon: bool = False


class Guard(Input):
    expected_revision: UUID
    expected_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    approve_canon: bool = False


class Update(Guard):
    markdown: str = Field(max_length=524288)


class Rename(Guard):
    path: str = Field(max_length=500)


class Link(Guard):
    target: UUID
    type: str = Field(min_length=1, max_length=80)


class Restore(Guard):
    revision_id: UUID


class ImportCommit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved: Literal[True]


class Template(BaseModel):
    type: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=200)


@router.get("/entity-types")
def entity_types(svc: Service) -> dict[str, Any]:
    return {"types": TYPES, "custom_types": True}


@router.post("/templates")
def template(body: Template, svc: Service) -> dict[str, str]:
    import yaml

    meta = Metadata(
        id=uuid4(),
        type=body.type,
        name=body.name,
        status="draft",
        revision=uuid4(),
        created_at=now(),
        updated_at=now(),
    )
    return {
        "markdown": "---\n"
        + yaml.safe_dump(meta.model_dump(mode="json"), allow_unicode=True, sort_keys=False)
        + "---\n",
        "folder": body.type if body.type in TYPES else "custom",
    }


@router.get("/entities")
@router.get("/search")
def search(
    svc: Service,
    q: str = Query(default="", max_length=200),
    status: Status = "canon",
    offset: int = Query(default=0, ge=0, le=100000),
    limit: int = Query(default=25, ge=1, le=100),
    mode: Literal["exact", "lexical", "semantic"] = "lexical",
    type: str | None = Query(default=None, min_length=1, max_length=80),
) -> dict[str, Any]:
    return svc.search(q, status, offset, limit, mode, type)


@router.post("/entities", status_code=201)
def create(body: Create, svc: Service) -> dict[str, Any]:
    return svc.mutate(
        "create",
        body.idempotency_key,
        raw=body.markdown.encode(),
        path=body.path,
        approve_canon=body.approve_canon,
    )


@router.get("/entities/{entity_id}")
def detail(entity_id: UUID, svc: Service) -> dict[str, Any]:
    result, raw = svc.read_entity(str(entity_id))
    from app.lore.document import parse

    parse(raw, require_metadata=False)
    result.update(markdown=raw.decode(), external_change=checksum(raw) != result["checksum"])
    return result


@router.get("/entities/{entity_id}/export")
def export(entity_id: UUID, svc: Service) -> Response:
    _, raw = svc.read_entity(str(entity_id))
    return Response(
        raw,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="lore.md"'},
    )


def guard(body: Guard) -> dict[str, Any]:
    return {
        "expected_revision": str(body.expected_revision),
        "expected_checksum": body.expected_checksum,
        "approve_canon": body.approve_canon,
    }


@router.put("/entities/{entity_id}")
def update(entity_id: UUID, body: Update, svc: Service) -> dict[str, Any]:
    return svc.mutate(
        "update",
        body.idempotency_key,
        entity_id=str(entity_id),
        raw=body.markdown.encode(),
        **guard(body),
    )


@router.post("/entities/{entity_id}/rename")
def rename(entity_id: UUID, body: Rename, svc: Service) -> dict[str, Any]:
    return svc.mutate(
        "rename", body.idempotency_key, entity_id=str(entity_id), path=body.path, **guard(body)
    )


@router.post("/entities/{entity_id}/relations")
def link(entity_id: UUID, body: Link, svc: Service) -> dict[str, Any]:
    return svc.mutate(
        "link",
        body.idempotency_key,
        entity_id=str(entity_id),
        relation={"target": str(body.target), "type": body.type},
        **guard(body),
    )


@router.get("/entities/{entity_id}/relations")
def relations(
    entity_id: UUID,
    svc: Service,
    status: Status = "canon",
    backlinks: bool = False,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict[str, Any]:
    entity = svc.entity(str(entity_id))
    if entity.status != status:
        return {"items": [], "has_more": False}
    stmt = (
        select(Relation, Entity)
        .join(Entity, Entity.id == Relation.entity_id)
        .where(Entity.owner_id == svc.owner, Entity.status == status, Entity.available.is_(True))
    )
    stmt = stmt.where(
        Relation.target_id == entity.id if backlinks else Relation.entity_id == entity.id
    )
    rows = svc.db.execute(stmt.order_by(Relation.id).offset(offset).limit(limit + 1)).all()
    items = []
    for rel, source in rows[:limit]:
        target = svc.db.get(Entity, rel.target_id) if rel.target_id else None
        if target and (
            target.owner_id != svc.owner or target.status != status or not target.available
        ):
            continue
        items.append(
            {
                "target_id": rel.target_id,
                "target": rel.target,
                "type": rel.type,
                "attachment": rel.attachment,
                "source_document": source.path,
                "source_entity": source.id,
                "source_line": rel.source_line,
                "fragment": rel.fragment,
                "source_revision": source.revision,
                "resolved": rel.target_id is not None,
            }
        )
    return {"items": items, "has_more": len(rows) > limit}


@router.get("/entities/{entity_id}/revisions")
def revisions(
    entity_id: UUID,
    svc: Service,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict[str, Any]:
    svc.entity(str(entity_id))
    rows = svc.db.scalars(
        select(Revision)
        .where(Revision.owner_id == svc.owner, Revision.entity_id == str(entity_id))
        .order_by(Revision.created_at.desc(), Revision.id)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "checksum": r.checksum,
                "path": r.path,
                "operation": r.operation,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows[:limit]
        ],
        "has_more": len(rows) > limit,
    }


@router.post("/entities/{entity_id}/restore")
def restore(entity_id: UUID, body: Restore, svc: Service) -> dict[str, Any]:
    return svc.mutate(
        "restore",
        body.idempotency_key,
        entity_id=str(entity_id),
        revision_id=str(body.revision_id),
        **guard(body),
    )


@router.post("/imports/preview")
def preview(svc: Service) -> dict[str, Any]:
    return svc.preview()


@router.post("/imports")
def import_commit(body: ImportCommit, svc: Service) -> dict[str, Any]:
    return svc.rebuild(body.fingerprint)


@router.post("/index/rebuild", status_code=202)
def rebuild(svc: Service) -> dict[str, str]:
    from app.lore.tasks import enqueue_index

    return {"job_id": enqueue_index(svc.owner), "status": "queued"}


@router.get("/index/status")
def index_status(svc: Service) -> dict[str, Any]:
    state = svc.db.get(IndexState, svc.owner)
    return {
        "status": state.status if state else "not_indexed",
        "scanned": state.scanned if state else 0,
        "generation": state.generation if state else None,
        "errors": state.errors if state else [],
    }


@router.get("/conflicts")
def conflicts(
    svc: Service,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict[str, Any]:
    rows = svc.db.scalars(
        select(Conflict)
        .where(Conflict.owner_id == svc.owner)
        .order_by(Conflict.created_at.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [
            {"id": r.id, "path": r.path, "code": r.code, "checksum": r.checksum}
            for r in rows[:limit]
        ],
        "has_more": len(rows) > limit,
    }


@router.get("/conflicts/{conflict_id}")
def conflict_detail(conflict_id: UUID, svc: Service) -> dict[str, str]:
    conflict = svc.db.get(Conflict, str(conflict_id))
    if not conflict or conflict.owner_id != svc.owner:
        raise LoreError("not_found", "Çakışma bulunamadı.", 404)
    return {
        "path": conflict.path,
        "code": conflict.code,
        "markdown": svc.storage.read(
            f".fantasy/conflicts/{conflict.checksum}.md", internal=True
        ).decode("utf-8", errors="replace"),
    }


@router.get("/duplicates")
def duplicates(svc: Service) -> dict[str, Any]:
    return {"candidates": svc.preview()["duplicate_candidates"], "automatic_merge": False}


class ProposalRequest(Guard):
    action: Literal["delete", "merge"]
    target_id: UUID | None = None
    reason: str = Field(min_length=1, max_length=1000)


@router.post("/entities/{entity_id}/proposals", status_code=201)
def propose(entity_id: UUID, body: ProposalRequest, svc: Service) -> dict[str, str]:
    from app.lore.models import Proposal

    entity = svc.entity(str(entity_id))
    if entity.revision != str(body.expected_revision) or entity.checksum != body.expected_checksum:
        raise LoreError("revision_conflict", "Öneri için güncel sürüm gerekiyor.")
    target = svc.entity(str(body.target_id)) if body.target_id else None
    if body.action == "merge" and (target is None or target.id == entity.id):
        raise LoreError("invalid_target", "Birleştirme için farklı bir hedef gerekiyor.", 422)
    proposal = Proposal(
        id=str(uuid4()),
        owner_id=svc.owner,
        action=body.action,
        entity_id=entity.id,
        revision=entity.revision,
        checksum=entity.checksum,
        target_id=target.id if target else None,
        target_revision=target.revision if target else None,
        target_checksum=target.checksum if target else None,
        reason=body.reason,
        created_at=now(),
    )
    svc.db.add(proposal)
    svc.db.commit()
    return {"id": proposal.id, "status": "proposed", "execution": "disabled"}


@router.get("/proposals")
def proposals(
    svc: Service,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict[str, Any]:
    from app.lore.models import Proposal

    rows = svc.db.scalars(
        select(Proposal)
        .where(Proposal.owner_id == svc.owner)
        .order_by(Proposal.created_at.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [
            {
                "id": p.id,
                "action": p.action,
                "entity_id": p.entity_id,
                "revision": p.revision,
                "checksum": p.checksum,
                "target_id": p.target_id,
                "target_revision": p.target_revision,
                "target_checksum": p.target_checksum,
                "reason": p.reason,
                "status": "proposed",
            }
            for p in rows[:limit]
        ],
        "has_more": len(rows) > limit,
    }


@router.get("/conflicts/{conflict_id}/export")
def conflict_export(conflict_id: UUID, svc: Service) -> Response:
    conflict = svc.db.get(Conflict, str(conflict_id))
    if not conflict or conflict.owner_id != svc.owner:
        raise LoreError("not_found", "Çakışma bulunamadı.", 404)
    return Response(
        svc.storage.read(f".fantasy/conflicts/{conflict.checksum}.md", internal=True),
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="conflict.md"'},
    )


@router.get("/timeline")
def timeline(
    svc: Service,
    status: Status = "canon",
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100000),
) -> dict[str, Any]:
    rows = svc.db.execute(
        select(
            Entity.id,
            Entity.name,
            Entity.type,
            Entity.path,
            Entity.status,
            Entity.revision,
            Entity.chronology,
        )
        .where(
            Entity.owner_id == svc.owner,
            Entity.available.is_(True),
            Entity.status == status,
            Entity.chronology.is_not(None)
            | (Entity.type.in_(["era", "event", "war", "chapter", "scene"])),
        )
        .order_by(Entity.chronology_order.asc().nulls_last(), Entity.normalized_name, Entity.id)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [dict(e._mapping) for e in rows[:limit]],
        "has_more": len(rows) > limit,
    }
