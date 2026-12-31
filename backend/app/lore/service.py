from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer, load_only

from app.config import get_settings
from app.lore.document import TYPES, LoreError, checksum, normalized, parse, references
from app.lore.models import Alias, Audit, Conflict, Entity, IndexState, Relation, Revision, Source
from app.lore.storage import Storage, parts


def now() -> datetime:
    return datetime.now(UTC)


class LoreService:
    def __init__(self, db: Session, owner: str):
        self.db, self.owner = db, owner
        self.storage = Storage(get_settings().vault_root, owner)

    def entity(self, entity_id: str) -> Entity:
        entity = self.db.get(Entity, entity_id)
        if not entity or entity.owner_id != self.owner:
            raise LoreError("not_found", "Varlık bulunamadı.", 404)
        return entity

    def read_entity(self, entity_id: str) -> tuple[dict[str, Any], bytes]:
        """Read API metadata and bytes behind the writer's publication boundary."""
        with self.storage.lock(shared=True):
            self.db.expire_all()
            entity = self.entity(entity_id)
            try:
                raw = self.storage.read(entity.path)
            except LoreError as exc:
                if exc.code == "not_found":
                    raise LoreError(
                        "document_unavailable", "Belge eksik; kasa kurtarma durumunu inceleyin."
                    ) from exc
                raise
            try:
                document = parse(raw, require_metadata=False)
            except LoreError:
                document = None  # Export still preserves invalid source bytes for repair.
            if document and document.metadata and str(document.metadata.id) != entity.id:
                raise LoreError("identity_changed", "Belgenin kimliği indeks ile uyuşmuyor.")
            return self.output(entity), raw

    def validate_path_owner(self, path: str, identity: str) -> None:
        # Unavailable rows still reserve identity; mirror Unicode filesystem collision rules.
        occupied = self.db.execute(
            select(Entity.id, Entity.path).where(
                Entity.owner_id == self.owner, Entity.id != identity
            )
        )
        if any(normalized(existing) == normalized(path) for _, existing in occupied):
            raise LoreError(
                "identity_changed", "Dosyanın kalıcı kimliği değişmiş; inceleme gerekiyor."
            )

    def output(self, entity: Entity) -> dict[str, Any]:
        return {
            "id": entity.id,
            "type": entity.type,
            "name": entity.name,
            "status": entity.status,
            "revision": entity.revision,
            "checksum": entity.checksum,
            "path": entity.path,
            "created_at": entity.created_at.isoformat(),
            "updated_at": entity.updated_at.isoformat(),
            "available": entity.available,
            "aliases": list(
                self.db.scalars(select(Alias.original).where(Alias.entity_id == entity.id))
            ),
            "sources": [
                {"document": entity.path, "revision": entity.revision, "checksum": entity.checksum}
            ]
            + [
                {"reference": s}
                for s in self.db.scalars(
                    select(Source.reference).where(Source.entity_id == entity.id)
                )
            ],
        }

    def record_conflict(self, path: str, code: str, raw: bytes) -> None:
        digest = checksum(raw)
        existing = self.db.scalar(
            select(Conflict).where(
                Conflict.owner_id == self.owner,
                Conflict.path == path,
                Conflict.code == code,
                Conflict.checksum == digest,
            )
        )
        if not existing:
            self.db.add(
                Conflict(
                    id=str(uuid4()),
                    owner_id=self.owner,
                    path=path,
                    code=code,
                    checksum=digest,
                    created_at=now(),
                )
            )
        archive = f".fantasy/conflicts/{digest}.md"
        try:
            self.storage.internal_write(archive, raw)
        except FileExistsError:
            pass

    def index_document(self, path: str, raw: bytes, generation: str, operation: str) -> Entity:
        doc = parse(raw)
        meta = doc.metadata
        assert meta is not None
        identity = str(meta.id)
        entity = self.db.get(Entity, identity)
        if entity and entity.owner_id != self.owner:
            raise LoreError("duplicate_id", "Belge kimliği zaten kullanılıyor.")
        self.validate_path_owner(path, identity)
        if entity is None:
            entity = Entity(id=identity, owner_id=self.owner)
            self.db.add(entity)
        entity.type, entity.name, entity.normalized_name = (
            meta.type,
            meta.name,
            normalized(meta.name),
        )
        entity.status, entity.path, entity.revision = meta.status, path, str(meta.revision)
        entity.checksum = checksum(raw)
        entity.created_at, entity.updated_at, entity.indexed_at = (
            meta.created_at,
            meta.updated_at,
            now(),
        )
        entity.available, entity.generation = True, generation
        entity.search_text = normalized(" ".join([meta.name, *meta.aliases, doc.body]))
        entity.chronology = meta.chronology.model_dump() if meta.chronology else None
        entity.chronology_order = meta.chronology.sort_order if meta.chronology else None
        entity.embedding = None
        entity.retrieval = {"embedding_status": "unavailable", "source_checksum": entity.checksum}
        self.db.flush()
        for model in (Alias, Relation, Source):
            self.db.execute(delete(model).where(model.entity_id == identity))
        for alias in {normalized(a): a for a in meta.aliases}.items():
            self.db.add(Alias(entity_id=identity, name=alias[0], original=alias[1]))
        for source in meta.sources:
            self.db.add(Source(id=str(uuid4()), entity_id=identity, reference=source))
        for relation in meta.relations:
            target = self.db.get(Entity, str(relation.target))
            target_id = target.id if target and target.owner_id == self.owner else None
            self.db.add(
                Relation(
                    id=str(uuid4()),
                    entity_id=identity,
                    target_id=target_id,
                    target=str(relation.target),
                    type=relation.type,
                    source_line=0,
                    attachment=False,
                )
            )
        for ref in references(doc.body):
            if len(ref["target"]) > 500:
                continue
            self.db.add(
                Relation(
                    id=str(uuid4()),
                    entity_id=identity,
                    target_id=None,
                    target=ref["target"],
                    type="attachment" if ref["attachment"] else "wikilink",
                    source_line=ref["line"],
                    fragment=ref["fragment"],
                    attachment=ref["attachment"],
                )
            )
        revision = self.db.get(Revision, str(meta.revision))
        if revision and (revision.checksum != entity.checksum or revision.owner_id != self.owner):
            # External editors may keep revision YAML; hash remains the actual content identity.
            revision_id = str(uuid4())
        else:
            revision_id = str(meta.revision)
        if not revision:
            revision_id = str(meta.revision)
        if not self.db.get(Revision, revision_id):
            self.db.add(
                Revision(
                    id=revision_id,
                    owner_id=self.owner,
                    entity_id=identity,
                    checksum=entity.checksum,
                    path=path,
                    created_at=now(),
                    operation=operation,
                )
            )
        try:
            self.storage.internal_write(f".fantasy/history/{entity.checksum}.md", raw)
        except FileExistsError:
            pass
        self.db.flush()
        return entity

    def resolve_links(self) -> None:
        entities = list(
            self.db.scalars(
                select(Entity)
                .options(load_only(Entity.id, Entity.name, Entity.path))
                .where(Entity.owner_id == self.owner, Entity.available.is_(True))
            )
        )
        names: dict[str, set[str]] = {}
        for entity in entities:
            for name in (
                entity.id,
                entity.name,
                entity.path,
                entity.path.removesuffix(".md"),
                entity.path.rsplit("/", 1)[-1].removesuffix(".md"),
            ):
                names.setdefault(normalized(name), set()).add(entity.id)
        for alias, identity in self.db.execute(
            select(Alias.name, Alias.entity_id).join(Entity).where(Entity.owner_id == self.owner)
        ):
            names.setdefault(alias, set()).add(identity)
        relations = self.db.scalars(
            select(Relation)
            .join(Entity, Entity.id == Relation.entity_id)
            .where(Entity.owner_id == self.owner)
        )
        for relation in relations:
            if relation.attachment:
                continue
            candidates = names.get(normalized(relation.target), set())
            relation.target_id = next(iter(candidates)) if len(candidates) == 1 else None

    def recover(self) -> None:
        with self.storage.directory([".fantasy", "requests"], create=True) as directory:
            import os

            names = sorted(os.listdir(directory))
        for name in names:
            if not name.endswith(".json"):
                continue
            journal = json.loads(self.storage.read(f".fantasy/requests/{name}", internal=True))
            if journal["state"] != "pending":
                continue
            try:
                raw = self.storage.read(journal["target"])
            except LoreError:
                raw = b""
            if checksum(raw) == journal["checksum"]:
                try:
                    entity = self.index_document(
                        journal["target"], raw, str(uuid4()), journal["operation"]
                    )
                    self.resolve_links()
                    self._audit(journal)
                    self.db.commit()
                    journal["state"], journal["result"] = "complete", self.output(entity)
                except (LoreError, IntegrityError) as exc:
                    # Permanent domain/constraint conflicts must not poison this owner's queue.
                    # Operational database failures remain pending and propagate for safe retry.
                    self.db.rollback()
                    code = exc.code if isinstance(exc, LoreError) else "index_conflict"
                    self.record_conflict(journal["target"], code, raw)
                    if journal.get("old"):
                        try:
                            held = self.storage.read(
                                f".fantasy/transactions/{journal['transaction']}.old", internal=True
                            )
                            self.record_conflict(journal["old"], "interrupted_previous", held)
                        except LoreError:
                            pass  # Original journal and transaction files are never discarded.
                    self.db.commit()
                    journal["state"], journal["error"] = "conflict", code
            else:
                if journal.get("old"):
                    try:
                        self.storage.restore_held(journal["old"], journal["transaction"])
                    except LoreError:
                        pass
                try:
                    held = self.storage.read(
                        f".fantasy/transactions/{journal['transaction']}.old", internal=True
                    )
                    self.record_conflict(
                        journal["old"] or journal["target"], "interrupted_previous", held
                    )
                except LoreError:
                    pass
                journal["state"] = "conflict"
                self.record_conflict(journal["target"], "interrupted_write", raw)
                self.db.commit()
            self.storage.json_write(f".fantasy/requests/{name}", journal)

    def _audit(self, journal: dict[str, Any]) -> None:
        if not self.db.scalar(
            select(Audit).where(Audit.owner_id == self.owner, Audit.request_key == journal["key"])
        ):
            self.db.add(
                Audit(
                    id=journal["transaction"],
                    owner_id=self.owner,
                    request_key=journal["key"],
                    entity_id=journal["entity"],
                    operation=journal["operation"],
                    created_at=now(),
                )
            )

    def mutate(
        self,
        operation: str,
        key: str,
        *,
        raw: bytes | None = None,
        entity_id: str | None = None,
        path: str | None = None,
        expected_revision: str | None = None,
        expected_checksum: str | None = None,
        revision_id: str | None = None,
        relation: dict[str, str] | None = None,
        approve_canon: bool = False,
        expected_sources: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        payload_hash = checksum(
            json.dumps(
                {
                    "operation": operation,
                    "raw": checksum(raw or b""),
                    "entity": entity_id,
                    "path": path,
                    "revision": expected_revision,
                    "checksum": expected_checksum,
                    "restore": revision_id,
                    "relation": relation,
                    "approve_canon": approve_canon,
                    **({"expected_sources": expected_sources} if expected_sources else {}),
                },
                sort_keys=True,
            ).encode()
        )
        request_path = f".fantasy/requests/{checksum(key.encode())}.json"
        with self.storage.lock():
            self.recover()
            try:
                prior = json.loads(self.storage.read(request_path, internal=True))
            except LoreError as exc:
                if exc.code != "not_found":
                    raise
                prior = None
            if prior:
                if prior["payload"] != payload_hash:
                    raise LoreError(
                        "idempotency_conflict", "İstek anahtarı farklı içerikle kullanıldı."
                    )
                if prior["state"] == "complete":
                    return dict(prior["result"])
                raise LoreError(
                    "pending_conflict", "Önceki istek için kurtarma incelemesi gerekiyor."
                )
            # Hold the same owner writer lock across source validation and publication.
            # Completed journals above remain replayable even after later source edits.
            if expected_sources:
                if len(expected_sources) > 8:
                    raise LoreError("source_limit", "En fazla sekiz kaynak kullanılabilir.", 422)
                for expected in expected_sources:
                    try:
                        source = self.entity(expected["entity_id"])
                        self.db.refresh(source)
                        source_raw = self.storage.read(source.path)
                        if (
                            not source.available
                            or source.revision != expected["revision"]
                            or source.checksum != expected["checksum"]
                            or checksum(source_raw) != expected["checksum"]
                        ):
                            raise LoreError(
                                "stale_approval", "Kaynak değişti; yeni öneri gerekiyor."
                            )
                    except LoreError as exc:
                        raise LoreError(
                            "stale_approval",
                            "Kaynak değişti veya erişilemiyor; yeni öneri gerekiyor.",
                        ) from exc
            old = None
            entity = self.entity(entity_id) if entity_id else None
            if entity:
                old = entity.path
                previous = self.storage.read(old)
                if (
                    entity.revision != expected_revision
                    or entity.checksum != expected_checksum
                    or checksum(previous) != expected_checksum
                ):
                    self.record_conflict(old, "revision_conflict", previous)
                    self.db.commit()
                    raise LoreError("revision_conflict", "Belge değişti; güncel sürümü inceleyin.")
                doc = parse(previous)
                if operation == "restore":
                    revision = self.db.get(Revision, revision_id)
                    if (
                        not revision
                        or revision.owner_id != self.owner
                        or revision.entity_id != entity.id
                    ):
                        raise LoreError("not_found", "Sürüm bulunamadı.", 404)
                    raw = self.storage.read(
                        f".fantasy/history/{revision.checksum}.md", internal=True
                    )
                elif operation == "link":
                    assert relation is not None
                    self.entity(relation["target"])
                    relations = list(doc.values.get("relations", []))
                    if relation not in relations:
                        relations.append(relation)
                    raw = doc.changed({"relations": relations})
                elif operation == "rename":
                    raw = previous
                assert raw is not None
                candidate = parse(raw)
                assert candidate.metadata is not None
                if str(candidate.metadata.id) != entity.id:
                    raise LoreError("identity_changed", "Kalıcı kimlik değiştirilemez.", 422)
                if (
                    candidate.metadata.status == "canon"
                    and entity.status != "canon"
                    and not approve_canon
                ):
                    raise LoreError("approval_required", "Kanon terfisi açık onay gerektirir.", 422)
                raw = candidate.changed({"revision": str(uuid4()), "updated_at": now().isoformat()})
            else:
                if operation != "create" or raw is None:
                    raise LoreError("invalid_operation", "Geçersiz işlem.", 422)
                doc = parse(raw)
                assert doc.metadata is not None
                if self.db.get(Entity, str(doc.metadata.id)):
                    raise LoreError("duplicate_id", "Kimlik zaten kullanılıyor.")
                if doc.metadata.status == "canon" and not approve_canon:
                    raise LoreError(
                        "approval_required", "Kanon oluşturma açık onay gerektirir.", 422
                    )
            assert raw is not None
            document = parse(raw)
            assert document.metadata is not None
            folder = document.metadata.type if document.metadata.type in TYPES else "custom"
            target = path or old or f"{folder}/{document.metadata.id}.md"
            parts(target)
            if not target.endswith(".md"):
                raise LoreError("extension", "Markdown dosya uzantısı gerekiyor.", 422)
            self.validate_path_owner(target, str(document.metadata.id))
            files = self.storage.scan(get_settings().vault_max_files)
            if old is None and len(files) + 1 > get_settings().vault_max_files:
                raise LoreError("scan_limit", "Kasa dosya sayısı sınırı aşıldı.", 413)
            # Case/Unicode filename collisions are rejected even on case-sensitive hosts.
            for existing in files:
                if normalized(existing) == normalized(target) and existing != old:
                    raise LoreError("filename_collision", "Dosya adı zaten kullanılıyor.")
            transaction = str(uuid4())
            journal: dict[str, Any] = {
                "key": key,
                "payload": payload_hash,
                "state": "pending",
                "transaction": transaction,
                "operation": operation,
                "entity": str(document.metadata.id),
                "target": target,
                "old": old,
                "checksum": checksum(raw),
            }
            self.storage.json_write(request_path, journal)
            try:
                self.storage.publish(target, raw, old, expected_checksum, transaction)
                entity = self.index_document(target, raw, transaction, operation)
                self.resolve_links()
                self._audit(journal)
                self.db.commit()
            except Exception:
                self.db.rollback()
                # Durable pending record is reconciled next time; never overwrite external files.
                raise
            journal["state"], journal["result"] = "complete", self.output(entity)
            self.storage.json_write(request_path, journal)
            return dict(journal["result"])

    def preview(self) -> dict[str, Any]:
        files = self.storage.scan(get_settings().vault_max_files)
        rows: list[dict[str, Any]] = []
        identities: dict[str, list[str]] = {}
        names: dict[str, list[str]] = {}
        paths: dict[str, list[str]] = {}
        for path in files:
            raw = self.storage.read(path)
            row: dict[str, Any] = {"path": path, "checksum": checksum(raw), "issues": []}
            try:
                doc = parse(raw)
                assert doc.metadata is not None
                row["id"] = str(doc.metadata.id)
                identities.setdefault(row["id"], []).append(path)
                for name in [doc.metadata.name, *doc.metadata.aliases]:
                    names.setdefault(normalized(name), []).append(path)
            except LoreError as exc:
                row["issues"].append(exc.code)
            paths.setdefault(normalized(path), []).append(path)
            rows.append(row)
        duplicates = [sorted(set(v)) for v in names.values() if len(set(v)) > 1]
        for row in rows:
            if len(identities.get(row.get("id", ""), [])) > 1:
                row["issues"].append("duplicate_id")
            if len(paths[normalized(row["path"])]) > 1:
                row["issues"].append("filename_collision")
        fingerprint = checksum(json.dumps(rows, sort_keys=True).encode())
        return {
            "fingerprint": fingerprint,
            "files": rows,
            "duplicate_candidates": duplicates,
            "count": len(rows),
            "destructive": False,
        }

    def rebuild(self, fingerprint: str | None = None) -> dict[str, Any]:
        with self.storage.lock():
            self.recover()
            preview = self.preview()
            if fingerprint is not None and preview["fingerprint"] != fingerprint:
                raise LoreError("preview_stale", "Önizlemeden sonra dosyalar değişti.")
            generation = str(uuid4())
            errors: list[dict[str, str]] = []
            for row in preview["files"]:
                raw = self.storage.read(row["path"])
                if checksum(raw) != row["checksum"]:
                    raise LoreError(
                        "scan_changed", "Tarama sırasında dosya değişti; tekrar deneyin."
                    )
                if row["issues"]:
                    for issue in row["issues"]:
                        errors.append({"path": row["path"], "code": issue})
                        self.record_conflict(row["path"], issue, raw)
                    continue
                existing = self.db.get(Entity, row["id"])
                if (
                    existing
                    and existing.owner_id == self.owner
                    and existing.checksum == row["checksum"]
                    and existing.path == row["path"]
                ):
                    existing.generation, existing.available = generation, True
                    continue
                try:
                    self.index_document(row["path"], raw, generation, "external")
                except LoreError as exc:
                    errors.append({"path": row["path"], "code": exc.code})
                    self.record_conflict(row["path"], exc.code, raw)
            # Recheck complete snapshot before invalidating missing entries.
            if self.preview()["fingerprint"] != preview["fingerprint"]:
                self.db.rollback()
                raise LoreError("scan_changed", "Tarama sırasında kasa değişti; tekrar deneyin.")
            for entity in self.db.scalars(
                select(Entity).where(Entity.owner_id == self.owner, Entity.generation != generation)
            ):
                if entity.available:
                    archived = self.storage.read(
                        f".fantasy/history/{entity.checksum}.md", internal=True
                    )
                    self.record_conflict(entity.path, "missing_or_invalid_source", archived)
                entity.available = False
            self.resolve_links()
            state = self.db.get(IndexState, self.owner)
            if not state:
                state = IndexState(owner_id=self.owner)
                self.db.add(state)
            state.generation, state.status = generation, "conflicts" if errors else "ready"
            state.scanned, state.updated_at, state.errors = preview["count"], now(), errors
            self.db.commit()
            return {
                "status": state.status,
                "scanned": state.scanned,
                "errors": errors,
                "generation": generation,
            }

    def search(
        self,
        query: str,
        status: str,
        offset: int,
        limit: int,
        mode: str = "lexical",
        entity_type: str | None = None,
    ) -> dict[str, Any]:
        q = normalized(query.strip())
        statement = (
            select(Entity)
            .options(defer(Entity.search_text), defer(Entity.embedding))
            .where(
                Entity.owner_id == self.owner, Entity.available.is_(True), Entity.status == status
            )
        )
        if entity_type:
            statement = statement.where(Entity.type == entity_type)
        if q:
            exact = or_(
                Entity.id == query,
                Entity.normalized_name == q,
                Entity.id.in_(select(Alias.entity_id).where(Alias.name == q)),
            )
            if mode == "exact":
                statement = statement.where(exact)
            elif self.db.get_bind().dialect.name == "postgresql":
                lexical = func.to_tsvector("simple", Entity.search_text).op("@@")(
                    func.plainto_tsquery("simple", q)
                )
                statement = statement.where(or_(exact, lexical))
            else:
                statement = statement.where(
                    or_(exact, Entity.search_text.contains(q, autoescape=True))
                )
        rows = self.db.scalars(
            statement.order_by(Entity.normalized_name, Entity.id).offset(offset).limit(limit + 1)
        ).all()
        return {
            "items": [self.output(e) for e in rows[:limit]],
            "has_more": len(rows) > limit,
            "offset": offset,
            "limit": limit,
            "mode": "lexical" if mode == "semantic" else mode,
            "semantic_available": False,
        }
