"""Conditional logical agents; model data never determines write authority."""

from __future__ import annotations

import re
from typing import Any, Literal, TypedDict, cast
from uuid import UUID, uuid5

import yaml
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.lore.document import LoreError, Metadata, checksum, parse
from app.lore.service import LoreService, now
from app.runtime.gateway import Blocked, Provider, call
from app.runtime.models import Approval, Task
from app.runtime.schemas import ConsistencyReport, LoreCorrection, ProposedChange
from app.runtime.service import digest, event
from app.visual.brief import describe, passage


class State(TypedDict):
    task_id: str


def build_graph(
    db: Session, task: Task, checkpointer: Any, provider: Provider | None = None
) -> Any:
    lore = LoreService(db, task.owner_id)

    def save(kind: str, **values: Any) -> dict[str, str]:
        task.state = {**task.state, **values}
        task.updated_at = now()
        event(db, task, kind)
        db.commit()
        return {"task_id": task.id}

    def intent(_: State) -> dict[str, str]:
        requested = task.request["intent"]
        resolved = (
            requested
            if requested != "auto"
            else ("update" if task.request["target_entity_id"] else "create")
        )
        return save(
            "intent",
            intent={
                "intent": resolved,
                "method": "explicit" if requested != "auto" else "deterministic",
            },
        )

    def research(_: State) -> dict[str, str]:
        visual_only = task.state["intent"]["intent"] == "visual"
        ids = list(task.request["source_entity_ids"])
        target = task.request["target_entity_id"]
        if target and target not in ids:
            ids.insert(0, target)
        findings: list[dict[str, Any]] = []
        name = task.request["name"]
        if visual_only and not ids:
            # An ambiguous name never authorizes combining different subjects.
            query = name or " ".join(task.original.split()[:12])[:200]
            matches = lore.search(query, "canon", 0, 2, "exact" if name else "lexical")["items"]
            if len(matches) == 1:
                ids.append(matches[0]["id"])
            elif matches:
                findings.append(
                    dict(
                        kind="ambiguity",
                        explanation="Birden fazla kayıt bulundu. Görsel Atölyesi’nde varlık seçin.",
                        source_entity_ids=[],
                        quote="",
                    )
                )
        if name and not visual_only:
            for status in ("canon", "draft", "proposed", "deprecated"):
                for item in lore.search(name, status, 0, 8, "exact")["items"]:
                    if item["id"] not in ids:
                        ids.append(item["id"])
                    if item["id"] != target:
                        findings.append(
                            dict(
                                kind="duplicate",
                                explanation="Aynı ad veya takma ad bulundu.",
                                source_entity_ids=[item["id"]],
                                quote=item["name"],
                            )
                        )
        # Bounded lexical fallback; explicit sources retain their labeled lifecycle status.
        if not ids and not visual_only:
            query = " ".join(task.original.split()[:12])[:200]
            ids.extend(item["id"] for item in lore.search(query, "canon", 0, 4, "lexical")["items"])
        sources = []
        for entity_id in ids[:8]:
            try:
                if visual_only:
                    row = lore.entity(entity_id)
                    if row.status != "canon" or not row.available:
                        continue
                item, raw = lore.read_entity(entity_id)
                if visual_only and (item["status"] != "canon" or not item["available"]):
                    continue
                if checksum(raw) != item["checksum"]:
                    raise Blocked("source_changed")
                sources.append(
                    dict(
                        entity_id=item["id"],
                        revision=item["revision"],
                        checksum=item["checksum"],
                        name=item["name"],
                        status=item["status"],
                        document=item["path"],
                        passage=passage(parse(raw).body, task.original)
                        if visual_only
                        else parse(raw).body[:1800],
                    )
                )
            except LoreError as exc:
                if entity_id == target:
                    raise Blocked("target_unavailable") from exc
                findings.append(
                    dict(
                        kind="missing_reference",
                        explanation="Kaynak bulunamadı veya erişilemiyor.",
                        source_entity_ids=[],
                        quote="",
                    )
                )
        available = {s["entity_id"] for s in sources}
        findings = [f for f in findings if all(i in available for i in f["source_entity_ids"])]
        return save("research", sources=sources, findings=findings[:20])

    def editor(_: State) -> dict[str, str]:
        terms = list(task.request["protected_terms"])
        if task.request["name"]:
            terms.append(task.request["name"])
        terms.extend(s["name"] for s in task.state["sources"])
        # Preserve proper nouns in the submission, including invented apostrophes/diacritics.
        terms.extend(re.findall(r"\b[A-ZÇĞİÖŞÜÄÂÊÎÔÛ][\w’'−-]+", task.original))
        result = call(
            db,
            task,
            "editor",
            {"text": task.original, "protected_terms": terms, "sources": task.state["sources"]},
            LoreCorrection,
            provider,
        )
        if any(term in task.original and term not in result.corrected_text for term in terms):
            raise Blocked("protected_term_changed")
        return save("editor", corrected_text=result.corrected_text)

    def consistency(_: State) -> dict[str, str]:
        sources = task.state["sources"]
        findings = list(task.state["findings"])
        if sources:
            result = call(
                db,
                task,
                "consistency",
                {"text": task.state["corrected_text"], "sources": sources},
                ConsistencyReport,
                provider,
            )
            by_id = {s["entity_id"]: s for s in sources}
            for finding in result.findings:
                if any(i not in by_id for i in finding.source_entity_ids):
                    raise Blocked("invalid_attribution")
                if finding.kind in {"contradiction", "timeline"} and (
                    not finding.source_entity_ids
                    or not finding.quote
                    or not any(
                        finding.quote in by_id[i]["passage"] for i in finding.source_entity_ids
                    )
                ):
                    raise Blocked("invalid_attribution")
                findings.append(finding.model_dump())
        return save("consistency", findings=findings[:20])

    def visual(_: State) -> dict[str, str]:
        task.status = "completed"
        return save(
            "visual",
            image_brief=describe(task.original, task.state["sources"]).model_dump(),
        )

    def archivist(_: State) -> dict[str, str]:
        if task.state["intent"]["intent"] == "research":
            task.status = "completed"
            return save("research_complete")
        target = task.request["target_entity_id"]
        before, revision, old_hash = "", None, None
        status = task.request["requested_status"]
        if target:
            item, raw = lore.read_entity(target)
            if checksum(raw) != item["checksum"]:
                raise Blocked("source_changed")
            before, revision, old_hash, status = (
                raw.decode(),
                item["revision"],
                item["checksum"],
                item["status"],
            )
            doc = parse(raw)
            # The input is a proposed full replacement body; the before/after diff is mandatory.
            status = (
                task.request["requested_status"]
                if task.request["requested_status"] != "draft"
                else item["status"]
            )
            after = doc.changed(
                {
                    "status": status,
                    "sources": list(
                        dict.fromkeys(
                            [*doc.values.get("sources", []), "fantasy-os:idea:" + task.id]
                        )
                    ),
                },
                body=task.state["corrected_text"],
            ).decode()
        else:
            target = str(uuid5(UUID(task.id), "entity"))
            stamp = task.created_at
            meta = Metadata(
                id=UUID(target),
                type=task.request["entity_type"],
                name=task.request["name"] or "Yeni taslak",
                status=status,
                revision=uuid5(UUID(task.id), "revision"),
                created_at=stamp,
                updated_at=stamp,
                sources=["fantasy-os:idea:" + task.id],
            )
            after = (
                "---\n"
                + yaml.safe_dump(meta.model_dump(mode="json"), allow_unicode=True, sort_keys=False)
                + "---\n"
                + task.state["corrected_text"]
            )
        risk: Literal["draft", "review"] = (
            "review" if before or task.state["findings"] or status != "draft" else "draft"
        )
        proposal = ProposedChange(
            operation="update" if before else "create",
            entity_id=target,
            before=before,
            after=after,
            expected_revision=revision,
            expected_checksum=old_hash,
            status=status,
            risk=risk,
            sources=task.state["sources"],
        ).model_dump(mode="json")
        if risk == "review":
            existing = db.scalar(select(Approval).where(Approval.task_id == task.id))
            if existing and existing.proposal_hash != digest(proposal):
                raise Blocked("proposal_conflict")
            if not existing:
                db.add(
                    Approval(
                        id=str(uuid5(UUID(task.id), "approval")),
                        task_id=task.id,
                        owner_id=task.owner_id,
                        proposal_hash=digest(proposal),
                        proposal=proposal,
                        status="pending",
                        created_at=now(),
                    )
                )
        return save("archivist", proposal=proposal)

    def approval(_: State) -> dict[str, str]:
        # Serialize the waiting-state commit with decide(), refreshing any cached row.
        record = db.scalar(
            select(Approval)
            .where(Approval.task_id == task.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        assert record is not None
        if record.status == "pending":
            task.status = "awaiting_approval"
            db.commit()
            interrupt({"approval_id": record.id, "proposal_hash": record.proposal_hash})
            db.refresh(record)
        if record.status != "approved":
            raise Blocked("rejected" if record.status == "rejected" else "stale_approval")
        if record.proposal_hash != digest(task.state["proposal"]):
            raise Blocked("proposal_conflict")
        return save("approval_verified")

    def apply(_: State) -> dict[str, str]:
        proposal = task.state["proposal"]
        if proposal["risk"] == "review":
            record = db.scalar(select(Approval).where(Approval.task_id == task.id))
            if (
                not record
                or record.status != "approved"
                or record.proposal_hash != digest(proposal)
            ):
                raise Blocked("approval_required")
        # Writer idempotency remains authoritative after a crash between publication and checkpoint.
        key = "runtime:" + task.id
        result = lore.mutate(
            proposal["operation"],
            key,
            raw=proposal["after"].encode(),
            entity_id=proposal["entity_id"] if proposal["operation"] == "update" else None,
            expected_revision=proposal["expected_revision"],
            expected_checksum=proposal["expected_checksum"],
            approve_canon=proposal["risk"] == "review",
            expected_sources=proposal["sources"],
        )
        task.status, task.error = "completed", None
        return save("applied", entity_id=result["id"])

    graph = StateGraph(State)
    for name, fn in (
        ("intent", intent),
        ("research", research),
        ("editor", editor),
        ("consistency", consistency),
        ("archivist", archivist),
        ("visual", visual),
        ("approval", approval),
        ("apply", apply),
    ):
        graph.add_node(name, cast(Any, fn))
    graph.add_edge(START, "intent")
    graph.add_edge("intent", "research")
    graph.add_conditional_edges(
        "research",
        lambda _: (
            "visual"
            if task.state["intent"]["intent"] == "visual"
            else "archivist"
            if task.state["intent"]["intent"] == "research"
            else "editor"
        ),
    )
    graph.add_edge("visual", END)
    graph.add_edge("editor", "consistency")
    graph.add_edge("consistency", "archivist")
    graph.add_conditional_edges(
        "archivist",
        lambda _: (
            END
            if task.status == "completed"
            else "approval"
            if task.state["proposal"]["risk"] == "review"
            else "apply"
        ),
    )
    graph.add_edge("approval", "apply")
    graph.add_edge("apply", END)
    return graph.compile(checkpointer=checkpointer)
