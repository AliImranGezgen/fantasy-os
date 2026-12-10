from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import pytest
import yaml
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base
from app.lore.document import LoreError, normalized, parse, references
from app.lore.service import LoreService
from app.models import User


def document(name="İzmir Işık", status="draft", body="Kayıp Äelûn kentinin kaydı.\n", **extra):
    values = dict(
        id=str(uuid4()),
        type="city",
        name=name,
        aliases=["IŞIK"],
        status=status,
        revision=str(uuid4()),
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
        sources=["el yazması: 7"],
        relations=[],
    )
    values.update(extra)
    return (
        "---\n"
        + yaml.safe_dump(values, allow_unicode=True, sort_keys=False)
        + "# author comment\nunknown: original\n---\n"
        + body
    ).encode()


@pytest.fixture
def service(tmp_path, monkeypatch):
    root = tmp_path / "vault"
    root.mkdir(mode=0o700)
    monkeypatch.setattr(get_settings(), "vault_root", str(root))
    engine = create_engine(
        "sqlite:///" + str(tmp_path / "test.db"), connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all(
            [
                User(
                    id="owner",
                    email="a@example.com",
                    display_name="A",
                    password_hash="x",
                    is_active=True,
                ),
                User(
                    id="other",
                    email="b@example.com",
                    display_name="B",
                    password_hash="x",
                    is_active=True,
                ),
            ]
        )
        db.commit()
    with Session(engine, expire_on_commit=False) as db:
        yield LoreService(db, "owner")
    engine.dispose()


def create(service, raw=None, path="cities/İzmir.md", key="create-1"):
    return service.mutate("create", key, raw=raw or document(), path=path)


def guards(item):
    return dict(
        entity_id=item["id"], expected_revision=item["revision"], expected_checksum=item["checksum"]
    )


def test_roundtrip_unicode_and_sources():
    raw = document(body="İzmir, IŞIK ve Äelûn.\r\n")
    doc = parse(raw)
    assert doc.render() == raw
    changed = doc.changed({"revision": str(uuid4())})
    assert parse(changed).body == doc.body
    assert b"# author comment\nunknown: original" in changed
    assert normalized("İZMİR") == "izmir"
    assert normalized("IŞIK") == "ışık"
    assert normalized("Äelûn") == "äelûn"


@pytest.mark.parametrize(
    "yaml_text", ["a: 1\na: 2", "x: !!python/object:foo {}", "x: &x [*x]", "[1, 2]", "x: ["]
)
def test_unsafe_yaml(yaml_text):
    with pytest.raises(LoreError):
        parse(("---\n" + yaml_text + "\n---\nBody").encode(), require_metadata=False)


def test_wikilinks_lines():
    body = "```\n[[ignored]]\n```\n[[İzmir#Tarih|şehir]] ![[map.png]]\n"
    refs = references(body)
    assert len(refs) == 2
    assert refs[0]["line"] == 4 and refs[0]["fragment"] == "Tarih"
    assert refs[1]["attachment"]


def test_create_rename_restore_idempotency(service):
    raw = document()
    item = create(service, raw)
    assert service.storage.read(item["path"]) == raw
    assert create(service, raw) == item
    with pytest.raises(LoreError, match="anahtarı"):
        create(service, document())
    renamed = service.mutate("rename", "rename-1", path="cities/Yeni.md", **guards(item))
    assert renamed["id"] == item["id"] and renamed["revision"] != item["revision"]
    assert parse(service.storage.read(renamed["path"])).body == parse(raw).body
    restored = service.mutate(
        "restore", "restore-1", revision_id=item["revision"], **guards(renamed)
    )
    assert restored["id"] == item["id"]
    assert service.search("IŞIK", "draft", 0, 10, "exact")["items"][0]["id"] == item["id"]
    assert service.search("", "canon", 0, 10)["items"] == []
    assert restored["sources"][0]["document"] == "cities/Yeni.md"


@pytest.mark.parametrize(
    "path", ["../secret.md", "/tmp/a.md", "a/../../b.md", "a\\b.md", ".fantasy/a.md"]
)
def test_path_traversal(service, path):
    with pytest.raises(LoreError):
        create(service, path=path)


def test_symlink_fifo_and_collision(service, tmp_path):
    item = create(service)
    owner_root = service.storage.root / "owner" / "notes"
    (owner_root / "escape").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(LoreError):
        service.storage.read("escape/foo.md")
    (owner_root / "escape").unlink()
    import os

    os.mkfifo(owner_root / "pipe.md")
    with pytest.raises(LoreError):
        service.storage.read("pipe.md")
    (owner_root / "pipe.md").unlink()
    with pytest.raises(LoreError):
        create(service, path="cities/İZMİR.md", key="collision")
    other = LoreService(service.db, "other")
    with pytest.raises(LoreError) as error:
        other.entity(item["id"])
    assert error.value.status == 404


def test_external_edit_preview_rebuild_and_stale_guard(service):
    item = create(service)
    path = service.storage.root / "owner" / "notes" / item["path"]
    raw = path.read_bytes().replace("Kayıp".encode(), b"Yeni")
    path.write_bytes(raw)
    with pytest.raises(LoreError) as error:
        service.mutate("rename", "stale-request", path="new.md", **guards(item))
    assert error.value.code == "revision_conflict"
    preview = service.preview()
    assert path.read_bytes() == raw
    result = service.rebuild(preview["fingerprint"])
    assert result["status"] == "ready"
    assert service.entity(item["id"]).checksum != item["checksum"]
    assert service.search("Yeni", "draft", 0, 10)["items"]
    path.write_bytes(raw + b"changed")
    with pytest.raises(LoreError) as error:
        service.rebuild(preview["fingerprint"])
    assert error.value.code == "preview_stale"


def test_relations_duplicate_candidates_and_rebuild(service):
    first = create(service)
    second = create(
        service,
        document(name="Äelûn", aliases=[], body="[[İzmir Işık#Tarih]]\n"),
        "other.md",
        "create-2",
    )
    service.mutate(
        "link",
        "link-request",
        relation={"target": first["id"], "type": "located_in"},
        **guards(second),
    )
    from app.lore.models import Relation

    rels = service.db.scalars(select(Relation).where(Relation.target_id == first["id"])).all()
    assert len(rels) == 2
    assert any(r.fragment == "Tarih" for r in rels)
    create(service, document(), "duplicate.md", "create-3")
    assert service.preview()["duplicate_candidates"]
    assert service.rebuild()["scanned"] == 3


def test_atomic_failure_recovery(service, monkeypatch):
    item = create(service)
    original = service.storage.read(item["path"])
    import os

    real_link = os.link

    def broken(src, dst, **kwargs):
        if str(src).endswith(".new"):
            raise OSError("simulated disk failure")
        return real_link(src, dst, **kwargs)

    monkeypatch.setattr(os, "link", broken)
    with pytest.raises(LoreError):
        service.mutate("update", "failure-request", raw=original + b"changed", **guards(item))
    assert service.storage.read(item["path"]) == original
    monkeypatch.setattr(os, "link", real_link)
    with service.storage.lock():
        service.recover()
    assert service.storage.read(item["path"]) == original


def test_concurrent_revision_updates(service):
    item = create(service)
    engine = service.db.get_bind()

    def change(n):
        with Session(engine, expire_on_commit=False) as db:
            svc = LoreService(db, "owner")
            try:
                return svc.mutate("rename", f"concurrent-{n}", path=f"city-{n}.md", **guards(item))[
                    "id"
                ]
            except LoreError as exc:
                return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(change, [1, 2]))
    assert results.count(item["id"]) == 1
    assert results.count("revision_conflict") == 1


def test_api_auth_csrf_and_owner(client, tmp_path, monkeypatch):
    root = tmp_path / "vault"
    root.mkdir()
    monkeypatch.setattr(get_settings(), "vault_root", str(root))
    assert client.get("/api/v1/entities").status_code == 401
    login = client.post(
        "/api/auth/login",
        headers={"origin": "http://localhost:3000"},
        json={"email": "author@example.com", "password": "a-long-test-password"},
    ).json()
    headers = {"origin": "http://localhost:3000", "X-CSRF-Token": login["csrf_token"]}
    body = {"markdown": document().decode(), "idempotency_key": "api-create"}
    assert client.post("/api/v1/entities", json=body).status_code == 403
    response = client.post("/api/v1/entities", json=body, headers=headers)
    assert response.status_code == 201, response.text
    entity = response.json()
    assert client.get("/api/v1/search").json()["items"] == []
    assert client.get("/api/v1/search?status=draft").json()["items"][0]["id"] == entity["id"]
    assert (
        client.get(f"/api/v1/entities/{entity['id']}/export").content == body["markdown"].encode()
    )


def test_canon_approval_missing_metadata_and_missing_file(service):
    raw = document(status="canon")
    with pytest.raises(LoreError) as error:
        create(service, raw)
    assert error.value.code == "approval_required"
    item = service.mutate("create", "canon-approved", raw=raw, approve_canon=True)
    assert service.search("", "canon", 0, 1)["items"][0]["id"] == item["id"]
    notes = service.storage.root / "owner" / "notes"
    incomplete = notes / "author-original.md"
    incomplete.write_bytes(b"Original prose, no generated metadata.\n")
    preview = service.preview()
    assert (
        "missing_metadata"
        in next(r for r in preview["files"] if r["path"] == "author-original.md")["issues"]
    )
    assert service.rebuild(preview["fingerprint"])["status"] == "conflicts"
    assert incomplete.read_bytes() == b"Original prose, no generated metadata.\n"
    (notes / item["path"]).unlink()
    service.rebuild()
    assert not service.entity(item["id"]).available
    from app.lore.models import Conflict

    assert service.db.scalar(select(Conflict).where(Conflict.code == "missing_or_invalid_source"))


def test_embedding_adapter_bounds_cache_and_validation(service):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app.lore.semantic import refresh_embedding, semantic_ids, vector_literal

    raw = document(body="long lore " * 1000)
    item = create(service, raw)
    entity = service.entity(item["id"])
    db = MagicMock()
    db.get_bind.return_value.dialect.name = "postgresql"
    provider = SimpleNamespace(model="fake-v1", embed=MagicMock(return_value=[0.01] * 384))
    assert refresh_embedding(db, entity, raw, provider)
    assert len(provider.embed.call_args.args[0]) <= 2201
    assert not refresh_embedding(db, entity, raw, provider)
    assert provider.embed.call_count == 1
    provider.model = "fake-v2"
    assert refresh_embedding(db, entity, raw, provider)
    with pytest.raises(ValueError):
        refresh_embedding(db, entity, raw + b"stale", provider)
    for vector in ([0.1], [float("nan")] * 384, [float("inf")] * 384):
        with pytest.raises(ValueError):
            vector_literal(vector)
    semantic_ids(db, "owner", "canon", "ışık", provider)
    query, params = db.scalars.call_args.args
    assert "embedding_checksum" in str(query) and "embedding_model" in str(query)
    assert (
        params["owner"] == "owner" and params["status"] == "canon" and params["model"] == "fake-v2"
    )


def test_api_proposals_and_restore_guard(client, tmp_path, monkeypatch):
    root = tmp_path / "vault"
    root.mkdir(mode=0o700)
    monkeypatch.setattr(get_settings(), "vault_root", str(root))
    login = client.post(
        "/api/auth/login",
        headers={"origin": "http://localhost:3000"},
        json={"email": "author@example.com", "password": "a-long-test-password"},
    ).json()
    headers = {"origin": "http://localhost:3000", "X-CSRF-Token": login["csrf_token"]}
    item = client.post(
        "/api/v1/entities",
        json={"markdown": document().decode(), "idempotency_key": "proposal-create"},
        headers=headers,
    ).json()
    body = {
        "expected_revision": item["revision"],
        "expected_checksum": item["checksum"],
        "idempotency_key": "proposal-only",
        "action": "delete",
        "reason": "Author review",
    }
    assert (
        client.post(f"/api/v1/entities/{item['id']}/proposals", json=body, headers=headers).json()[
            "execution"
        ]
        == "disabled"
    )
    assert client.get(f"/api/v1/entities/{item['id']}").status_code == 200
    assert len(client.get("/api/v1/proposals").json()["items"]) == 1
    body = {
        "expected_revision": str(uuid4()),
        "expected_checksum": item["checksum"],
        "idempotency_key": "restore-stale",
        "revision_id": item["revision"],
    }
    assert (
        client.post(
            f"/api/v1/entities/{item['id']}/restore", json=body, headers=headers
        ).status_code
        == 409
    )
