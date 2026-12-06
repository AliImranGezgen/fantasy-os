"""Independent synthetic failure-injection checks for author content preservation."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from test_lore import create, document, guards
from test_lore import service as service

from app.lore.document import LoreError, checksum, parse
from app.lore.models import Audit, Entity
from app.lore.service import LoreService


def test_database_failure_reconciles_idempotent_write(service, monkeypatch):
    initial = create(service)
    original = service.storage.read(initial["path"])
    replacement = original + "Yeni satır.\n".encode()
    with monkeypatch.context() as patch:

        def fail_commit():
            raise SQLAlchemyError("simulated unavailable database")

        patch.setattr(service.db, "commit", fail_commit)
        with pytest.raises(SQLAlchemyError):
            service.mutate("update", "database-failure", raw=replacement, **guards(initial))
    published = service.storage.read(initial["path"])
    assert parse(published).body.endswith("Yeni satır.\n")
    assert (
        service.storage.read(f".fantasy/history/{initial['checksum']}.md", internal=True)
        == original
    )
    service.db.expire_all()
    result = service.mutate("update", "database-failure", raw=replacement, **guards(initial))
    assert result["checksum"] == checksum(published)
    assert service.entity(result["id"]).checksum == checksum(published)
    assert (
        len(service.db.scalars(select(Audit).where(Audit.request_key == "database-failure")).all())
        == 1
    )


def test_external_replacement_during_publication_is_preserved(service, monkeypatch):
    initial = create(service)
    original = service.storage.read(initial["path"])
    external = original + b"external editor version\n"
    destination = service.storage.root / service.owner / "notes" / initial["path"]
    link = os.link

    def race(src, dst, **kwargs):
        if str(src).endswith(".new"):
            destination.write_bytes(external)
        return link(src, dst, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", race)
        with pytest.raises(LoreError):
            service.mutate(
                "update", "external-race", raw=original + b"app edit\n", **guards(initial)
            )
    assert destination.read_bytes() == external
    with service.storage.lock():
        service.recover()
    assert destination.read_bytes() == external
    assert (
        service.storage.read(f".fantasy/history/{initial['checksum']}.md", internal=True)
        == original
    )


def test_preview_preserves_missing_metadata_and_duplicate_ids(service):
    initial = create(service)
    notes = service.storage.root / service.owner / "notes"
    raw = service.storage.read(initial["path"])
    (notes / "duplicate.md").write_bytes(raw)
    prose = "# Yazarın özgün notu\nHenüz metadata yok.\n".encode()
    (notes / "unclassified.md").write_bytes(prose)
    before = {str(p.relative_to(notes)): p.read_bytes() for p in notes.rglob("*.md")}
    preview = service.preview()
    assert any("missing_metadata" in row["issues"] for row in preview["files"])
    assert sum("duplicate_id" in row["issues"] for row in preview["files"]) == 2
    result = service.rebuild(preview["fingerprint"])
    assert result["status"] == "conflicts"
    assert before == {str(p.relative_to(notes)): p.read_bytes() for p in notes.rglob("*.md")}
    assert not service.search("", "draft", 0, 100)["items"]


def test_canon_promotion_and_restore_require_current_revision(service):
    initial = create(service)
    original = service.storage.read(initial["path"])
    proposed = parse(original).changed({"status": "canon"})
    with pytest.raises(LoreError) as denied:
        service.mutate("update", "unapproved-promotion", raw=proposed, **guards(initial))
    assert denied.value.code == "approval_required"
    approved = service.mutate(
        "update", "approved-promotion", raw=proposed, approve_canon=True, **guards(initial)
    )
    assert service.search("", "canon", 0, 25)["items"][0]["id"] == initial["id"]
    with pytest.raises(LoreError) as stale:
        service.mutate(
            "restore", "stale-restore", revision_id=initial["revision"], **guards(initial)
        )
    assert stale.value.code == "revision_conflict"
    assert service.entity(initial["id"]).checksum == approved["checksum"]


def test_cross_owner_index_lookup_and_history_are_isolated(service):
    initial = create(service)
    other = LoreService(service.db, "other")
    assert not other.search(initial["id"], "draft", 0, 25, "exact")["items"]
    with pytest.raises(LoreError) as denied:
        other.mutate("restore", "other-restore", revision_id=initial["revision"], **guards(initial))
    assert denied.value.status == 404
    assert service.db.get(Entity, initial["id"]).owner_id == "owner"
    # A known UUID never authorizes importing someone else's indexed identity.
    with pytest.raises(LoreError):
        other.mutate(
            "create", "other-create", raw=document(id=initial["id"], revision=str(uuid4()))
        )


def test_index_queue_failure_has_explicit_state(monkeypatch):
    from redis.exceptions import ConnectionError

    from app.lore import tasks

    def unavailable():
        raise ConnectionError("synthetic outage")

    monkeypatch.setattr(tasks, "get_redis", unavailable)
    with pytest.raises(LoreError) as failure:
        tasks.enqueue_index("owner")
    assert failure.value.code == "queue_unavailable" and failure.value.status == 503


def test_literal_examples_do_not_invent_relationships():
    from app.lore.document import references

    body = (
        "  ```markdown\n[[example]]\n  ```\n"
        "\\[[escaped]]\n<!-- [[hidden]] -->\n%% [[obsidian comment]] %%\n"
        "    [[indented code]]\n``[[inline code]]``\n[[Gerçek#^blok]]\n"
        "~~~\n[[unterminated code]]\n"
    )
    assert references(body) == [
        {"target": "Gerçek", "fragment": "^blok", "attachment": False, "line": 9}
    ]


def test_cold_worker_import_registers_foreign_keys():
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            "from app.lore import tasks; from app.db import Base; "
            "assert 'users' in Base.metadata.tables; "
            "assert all(fk.column is not None for t in Base.metadata.tables.values() "
            "for fk in t.foreign_keys)",
        ],
        check=True,
        timeout=15,
    )


def test_worker_failure_is_visible_in_index_status(service, monkeypatch):
    from sqlalchemy.orm import Session

    from app.lore import tasks
    from app.lore.models import IndexState

    monkeypatch.setattr(tasks, "session_factory", lambda: Session(service.db.get_bind()))

    def fail_scan(self):
        raise LoreError("scan_changed", "Synthetic concurrent edit")

    monkeypatch.setattr(LoreService, "rebuild", fail_scan)
    with pytest.raises(LoreError):
        tasks.reindex(service.owner)
    service.db.expire_all()
    state = service.db.get(IndexState, service.owner)
    assert state.status == "failed" and state.errors == [{"code": "scan_changed"}]
