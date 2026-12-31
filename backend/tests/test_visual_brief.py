from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import ValidationError
from sqlalchemy import func, select
from test_lore import create, document, guards, service  # noqa: F401

from app.lore.document import LoreError, parse
from app.lore.service import LoreService
from app.runtime.models import Cache, Usage
from app.runtime.schemas import IdeaInput
from app.runtime.service import RuntimeService
from app.runtime.tasks import execute
from app.visual.brief import BriefInput, prepare


def canon(lore, body):
    return lore.mutate(
        "create", "source-1", raw=document(status="canon", body=body), approve_canon=True
    )


def test_grounding_uses_late_evidence_distinguishes_ambiguity(service):  # noqa: F811
    intro = "Özel kayıt.\n" * 500
    evidence = "Surlar siyahtır.\nÇatı rengi: mavi\nÇatı rengi: beyaz\nKulenin boyu bilinmiyor."
    item = canon(service, intro + evidence)
    original = "  İzmir Işık kentini çiz.  "
    result = prepare(service, BriefInput(original=original, entity_ids=[item["id"]]), [])
    assert result["description"] == original
    assert result["sources"] == [
        dict(
            entity_id=item["id"],
            path=item["path"],
            passage=evidence,
            name=item["name"],
            checksum=item["checksum"],
            revision=item["revision"],
            status="canon",
        )
    ]
    assert result["required_traits"] == ["İzmir Işık — Surlar siyahtır."]
    assert result["conflicts"] == [
        "İzmir Işık — Çatı rengi: mavi",
        "İzmir Işık — Çatı rengi: beyaz",
    ]
    assert any("bilinmiyor" in gap for gap in result["unknown_details"])
    assert result["assumptions"]
    assert "Özel kayıt" not in result["prompt"]
    assert item["path"] not in result["prompt"]
    assert original in result["prompt"]
    assert service.db.scalar(select(Usage)) is None


def test_filter_before_retrieval_and_draft_opt_in(service):  # noqa: F811
    canon_item = canon(service, "Arşiv belgesi.")
    draft = create(service, document(name="Ada", body="Kule altındır."), path="Ada.md")
    body = BriefInput(original="Şehir", entity_ids=[draft["id"], canon_item["id"]])
    with pytest.raises(LoreError, match="erişilemiyor"):
        prepare(service, body, [])
    explicit = body.model_copy(update={"include_drafts": True})
    result = prepare(service, explicit, [])
    assert [s["status"] for s in result["sources"]] == ["canon", "draft"]
    assert result["unknown_details"] and not result["conflicts"]
    assert result["required_traits"] == []
    assert "Kule altındır." in result["prompt"]
    with pytest.raises(LoreError, match="erişilemiyor"):
        prepare(LoreService(service.db, "other"), explicit, [])


def test_cache_is_revalidated_even_before_reindex(service, monkeypatch):  # noqa: F811
    item = canon(service, "Taş kule.")
    body = BriefInput(original="Kent", entity_ids=[item["id"]])
    with service.storage.lock(shared=True):
        first = prepare(service, body, [])
    service.db.commit()
    with monkeypatch.context() as patch:
        patch.setattr("app.visual.brief.parse", lambda raw: pytest.fail("cache miss"))
        assert prepare(service, body, []) == first
    raw = service.storage.read(item["path"])
    updated = service.mutate(
        "update",
        "new-version",
        raw=parse(raw).changed({}, body="Kırmızı kule."),
        approve_canon=True,
        **guards(item),
    )
    second = prepare(service, body, [])
    assert second != first and second["sources"][0]["revision"] == updated["revision"]
    assert service.db.scalar(select(func.count()).select_from(Cache)) == 2
    (service.storage.root / service.owner / "notes" / item["path"]).write_bytes(raw)
    with pytest.raises(LoreError, match="değişti"):
        prepare(service, body, [])


def test_reference_identity_and_relationship(service):  # noqa: F811
    item = canon(service, "Mavi kule.")
    identity = str(uuid4())
    body = BriefInput(original="Çiz", entity_ids=[item["id"]], reference_ids=[identity])
    ref = dict(id=identity, status="canon", entity_ids=[item["id"]], checksum="a" * 64)
    assert prepare(service, body, [ref])["reference_ids"] == [identity]
    for invalid in (
        [],
        [dict(ref, status="draft")],
        [dict(ref, id=str(uuid4()))],
        [dict(ref, entity_ids=[str(uuid4())])],
    ):
        with pytest.raises(LoreError):
            prepare(service, body, invalid)
    with pytest.raises(ValidationError):
        BriefInput(original="Çiz", entity_ids=[item["id"]], reference_ids=[identity] * 2)


def test_visual_agent_never_generates_or_reads_drafts(service):  # noqa: F811
    source = canon(service, "Mavi kule.")
    draft = create(service, document(name="Ada", body="Altın kule."), path="Ada.md")
    runtime = RuntimeService(service.db, service.owner)
    task = runtime.submit(
        IdeaInput(
            idempotency_key="visual-test",
            text="Kule çiz",
            intent="visual",
            source_entity_ids=[draft["id"], source["id"]],
        )
    )
    assert execute(service.db, task, InMemorySaver())["status"] == "completed"
    outcome = runtime.outcome(task)
    assert outcome.image_brief.source_entity_ids == [source["id"]]
    assert outcome.image_brief.required_traits == ["İzmir Işık — Mavi kule."]
    assert "Altın" not in str(task.state)
    assert outcome.image_id is None
    assert service.db.scalar(select(Usage)) is None


def test_homonyms_do_not_share_visual_traits(service):  # noqa: F811
    item = canon(service, "Gözleri mavi. Gözleri yeşil.")
    service.mutate(
        "create",
        "source-2",
        raw=document(status="canon", body="Gözleri ela."),
        path="cities/Diğer.md",
        approve_canon=True,
    )
    runtime = RuntimeService(service.db, service.owner)
    task = runtime.submit(
        IdeaInput(
            idempotency_key="visual-homonym", text="Portre", intent="visual", name=item["name"]
        )
    )
    execute(service.db, task, InMemorySaver())
    outcome = runtime.outcome(task)
    assert outcome.findings[0].kind == "ambiguity"
    assert not outcome.sources
    result = prepare(service, BriefInput(original="Portre", entity_ids=[item["id"]]), [])
    assert len(result["conflicts"]) == 2
    assert "Gözleri ela." not in result["prompt"]
    assert not result["required_traits"]
