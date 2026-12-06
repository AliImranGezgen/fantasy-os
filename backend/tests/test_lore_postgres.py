"""Disposable PostgreSQL/pgvector coverage; no external model API calls."""

import os
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session
from test_lore import document

from app.config import get_settings
from app.lore.models import (
    Alias,
    Audit,
    Conflict,
    Entity,
    IndexState,
    Proposal,
    Relation,
    Revision,
    Source,
)
from app.lore.semantic import refresh_embedding, semantic_ids
from app.lore.service import LoreService
from app.models import User


@pytest.mark.integration
def test_postgres_lexical_vector_rebuild(tmp_path, monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Explicit disposable PostgreSQL URL required")
    root = tmp_path / "vault"
    root.mkdir(mode=0o700)
    monkeypatch.setattr(get_settings(), "vault_root", str(root))
    engine = create_engine(url)
    owner = str(uuid4())
    with Session(engine, expire_on_commit=False) as db:
        db.add(
            User(
                id=owner,
                email=f"{owner}@example.com",
                display_name="Fixture",
                password_hash="unused",
                is_active=True,
            )
        )
        db.commit()
        try:
            svc = LoreService(db, owner)
            raw = document(body="IŞIK kentinde yıldız yazıtları.\n")
            item = svc.mutate("create", "pg-create", raw=raw)
            assert svc.search("yıldız", "draft", 0, 25)["items"][0]["id"] == item["id"]
            assert svc.search("ışık", "draft", 0, 25, "exact")["items"]
            entity = svc.entity(item["id"])
            provider = SimpleNamespace(
                model="synthetic-v1", embed=MagicMock(return_value=[0.01] * 384)
            )
            assert refresh_embedding(db, entity, raw, provider)
            db.commit()
            assert not refresh_embedding(db, entity, raw, provider)
            assert semantic_ids(db, owner, "draft", "kent", provider) == [item["id"]]
            assert semantic_ids(db, owner, "canon", "kent", provider) == []
            assert semantic_ids(db, str(uuid4()), "draft", "kent", provider) == []
            provider.model = "other-model"
            assert semantic_ids(db, owner, "draft", "kent", provider) == []
            path = root / owner / "notes" / item["path"]
            changed = raw + "Yeni yazıt.\n".encode()
            path.write_bytes(changed)
            assert svc.rebuild()["status"] == "ready"
            provider.model = "synthetic-v1"
            assert semantic_ids(db, owner, "draft", "kent", provider) == []
            assert refresh_embedding(db, svc.entity(item["id"]), changed, provider)
            db.commit()
        finally:
            db.rollback()
            ids = select(Entity.id).where(Entity.owner_id == owner)
            for model in (Alias, Relation, Source):
                db.execute(delete(model).where(model.entity_id.in_(ids)))
            for model in (Audit, Conflict, IndexState, Proposal, Revision, Entity):
                db.execute(delete(model).where(model.owner_id == owner))
            db.execute(delete(User).where(User.id == owner))
            db.commit()
    engine.dispose()
