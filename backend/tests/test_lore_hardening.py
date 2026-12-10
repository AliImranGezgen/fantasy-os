"""PR #2 regressions using only isolated synthetic vaults."""

import json
from uuid import uuid4

import pytest
from sqlalchemy import select
from test_lore import create, document, guards
from test_lore import service as service

from app.config import Settings, get_settings
from app.lore.document import LoreError, checksum, parse
from app.lore.models import Conflict, Entity


@pytest.mark.parametrize("rebuild", [False, True])
def test_indexed_missing_path_is_reserved_before_publication(service, rebuild):
    original = create(service)
    root = service.storage.root / service.owner
    path = root / "notes" / original["path"]
    path.unlink()
    if rebuild:
        service.rebuild()
        assert not service.entity(original["id"]).available
    journals = sorted((root / ".fantasy" / "requests").glob("*.json"))
    with pytest.raises(LoreError) as rejected:
        create(service, document(), path=original["path"], key="conflicting-create")
    assert rejected.value.code == "identity_changed"
    assert not path.exists()
    assert service.entity(original["id"]).path == original["path"]
    assert journals == sorted((root / ".fantasy" / "requests").glob("*.json"))
    unrelated = create(service, document(), path="unrelated.md", key="unrelated-create")
    assert unrelated["id"] != original["id"]


@pytest.mark.parametrize("limit", [1, 2, Settings.model_fields["vault_max_files"].default])
def test_prospective_file_limit_and_edits_at_capacity(service, monkeypatch, limit):
    monkeypatch.setattr(get_settings(), "vault_max_files", limit)
    original = create(service, path="original.md")
    notes = service.storage.root / service.owner / "notes"
    for index in range(limit - 1):
        (notes / f"fixture-{index}.md").write_bytes(document(name=f"Yer {index}"))
    before = {p.name for p in notes.iterdir()}
    requests = notes.parent / ".fantasy" / "requests"
    before_journals = {p.name for p in requests.iterdir()}
    raw = document()
    rejected_id = str(parse(raw).metadata.id)
    with pytest.raises(LoreError) as rejected:
        create(service, raw, path="overflow.md", key="over-capacity")
    assert rejected.value.code == "scan_limit"
    assert before == {p.name for p in notes.iterdir()}
    assert before_journals == {p.name for p in requests.iterdir()}
    assert service.db.get(Entity, rejected_id) is None
    updated = service.mutate(
        "update",
        "at-capacity-update",
        raw=service.storage.read(original["path"]) + b"edit\n",
        **guards(original),
    )
    renamed = service.mutate(
        "rename", "at-capacity-rename", path="nested/deep/renamed.md", **guards(updated)
    )
    assert renamed["id"] == original["id"]
    assert len(service.storage.scan(limit)) == limit


def test_legacy_permanent_journal_conflict_is_terminal_and_preserved(service):
    original = create(service, path="reserved.md")
    path = service.storage.root / service.owner / "notes" / original["path"]
    path.unlink()
    service.rebuild()
    raw = document(name="Conflicting legacy publication")
    transaction = str(uuid4())
    journal = {
        "key": "legacy-conflict",
        "payload": "legacy",
        "state": "pending",
        "transaction": transaction,
        "operation": "create",
        "entity": str(parse(raw).metadata.id),
        "target": original["path"],
        "old": None,
        "checksum": checksum(raw),
    }
    journal_path = f".fantasy/requests/{checksum(journal['key'].encode())}.json"
    service.storage.json_write(journal_path, journal)
    service.storage.publish(original["path"], raw, None, None, transaction)
    with service.storage.lock():
        service.recover()
        service.recover()
    saved = json.loads(service.storage.read(journal_path, internal=True))
    assert saved["state"] == "conflict" and saved["error"] == "identity_changed"
    assert path.read_bytes() == raw
    assert service.entity(original["id"]).id == original["id"]
    assert service.db.get(Entity, journal["entity"]) is None
    with pytest.raises(LoreError) as wrong_identity:
        service.read_entity(original["id"])
    assert wrong_identity.value.code == "identity_changed"
    assert service.db.scalar(select(Conflict).where(Conflict.code == "identity_changed"))
    assert service.storage.read(f".fantasy/conflicts/{checksum(raw)}.md", internal=True) == raw
    create(service, path="unrelated.md", key="after-legacy-conflict")
    service.rebuild()


def test_api_reader_waits_for_complete_publication(service, monkeypatch):
    import os
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from sqlalchemy.orm import Session

    from app.lore import storage
    from app.lore.service import LoreService

    initial = create(service, path="reader.md")
    raw = service.storage.read(initial["path"])
    engine = service.db.get_bind()
    paused, release, reading = Event(), Event(), Event()
    real_link, real_flock = os.link, storage.fcntl.flock

    def pause_link(src, dst, **kwargs):
        if str(src).endswith(".new"):
            paused.set()
            assert release.wait(5)
        return real_link(src, dst, **kwargs)

    def observe_lock(fd, mode):
        if mode & storage.fcntl.LOCK_SH:
            reading.set()
        return real_flock(fd, mode)

    def write():
        with Session(engine, expire_on_commit=False) as db:
            return LoreService(db, service.owner).mutate(
                "update", "reader-update", raw=raw + b"complete update\n", **guards(initial)
            )

    def read():
        with Session(engine, expire_on_commit=False) as db:
            svc = LoreService(db, service.owner)
            svc.entity(initial["id"])
            return svc.read_entity(initial["id"])

    monkeypatch.setattr(os, "link", pause_link)
    monkeypatch.setattr(storage.fcntl, "flock", observe_lock)
    with ThreadPoolExecutor(max_workers=2) as pool:
        writer = pool.submit(write)
        try:
            assert paused.wait(5)
            reader = pool.submit(read)
            assert reading.wait(5)
            assert not reader.done()
        finally:
            release.set()
        updated = writer.result(timeout=5)
        metadata, content = reader.result(timeout=5)
    assert metadata["revision"] == updated["revision"]
    assert metadata["checksum"] == checksum(content)
    assert parse(content).body.endswith("complete update\n")


@pytest.mark.parametrize("external_replacement", [False, True])
def test_crash_in_absent_interval_preserves_versions(service, monkeypatch, external_replacement):
    import os

    class InterruptedProcess(BaseException):
        pass

    original = create(service, path="crash.md")
    raw = service.storage.read(original["path"])
    path = service.storage.root / service.owner / "notes" / original["path"]
    real_link = os.link

    def interrupt(src, dst, **kwargs):
        if str(src).endswith(".new"):
            raise InterruptedProcess()
        return real_link(src, dst, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "link", interrupt)
        with pytest.raises(InterruptedProcess):
            service.mutate("update", "crash-operation", raw=raw + b"app\n", **guards(original))
    service.db.rollback()
    assert not path.exists()
    with pytest.raises(LoreError) as unavailable:
        service.read_entity(original["id"])
    assert unavailable.value.code == "document_unavailable"
    external = raw + b"external replacement\n"
    if external_replacement:
        path.write_bytes(external)
    with service.storage.lock():
        service.recover()
        service.recover()
    assert path.read_bytes() == (external if external_replacement else raw)
    assert service.storage.read(f".fantasy/history/{checksum(raw)}.md", internal=True) == raw
    saved = json.loads(
        service.storage.read(
            f".fantasy/requests/{checksum(b'crash-operation')}.json", internal=True
        )
    )
    assert saved["state"] == "conflict"
    create(service, path="after-crash.md", key="after-crash-operation")


def test_open_external_descriptor_keeps_late_edits_in_recovery_copy(service, monkeypatch):
    import os

    initial = create(service, path="open-editor.md")
    raw = service.storage.read(initial["path"])
    path = service.storage.root / service.owner / "notes" / initial["path"]
    real_link = os.link
    with path.open("ab", buffering=0) as external:

        def late_edit(src, dst, **kwargs):
            if str(src).endswith(".new"):
                external.write(b"late external edit\n")
                os.fsync(external.fileno())
            return real_link(src, dst, **kwargs)

        monkeypatch.setattr(os, "link", late_edit)
        result = service.mutate("update", "late-editor", raw=raw + b"app\n", **guards(initial))
    journal = json.loads(
        service.storage.read(f".fantasy/requests/{checksum(b'late-editor')}.json", internal=True)
    )
    held = service.storage.read(
        f".fantasy/transactions/{journal['transaction']}.old", internal=True
    )
    assert held == raw + b"late external edit\n"
    assert service.storage.read(f".fantasy/history/{checksum(raw)}.md", internal=True) == raw
    assert checksum(path.read_bytes()) == result["checksum"]
