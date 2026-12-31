"""Owner-scoped submissions, durable decisions and application state."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.lore.document import LoreError, checksum
from app.lore.service import LoreService, now
from app.runtime.models import Approval, Event, Task
from app.runtime.schemas import ApprovalDecision, IdeaInput, WorkflowOutcome


def digest(value: Any) -> str:
    return checksum(json.dumps(value, sort_keys=True, ensure_ascii=False).encode())


def event(db: Session, task: Task, kind: str, **details: Any) -> None:
    db.add(
        Event(
            id=str(uuid4()),
            task_id=task.id,
            owner_id=task.owner_id,
            kind=kind,
            details=details,
            created_at=now(),
        )
    )


class RuntimeService:
    def __init__(self, db: Session, owner: str):
        self.db, self.owner = db, owner

    def task(self, task_id: str) -> Task:
        task = self.db.get(Task, task_id)
        if not task or task.owner_id != self.owner:
            raise LoreError("not_found", "Görev bulunamadı.", 404)
        return task

    def submit(self, body: IdeaInput) -> Task:
        data = body.model_dump(mode="json")
        fingerprint = digest(data)
        existing = self.db.scalar(
            select(Task).where(
                Task.owner_id == self.owner, Task.request_key == body.idempotency_key
            )
        )
        if existing:
            if existing.input_hash != fingerprint:
                raise LoreError(
                    "idempotency_conflict", "İstek anahtarı farklı içerikle kullanıldı."
                )
            return existing
        settings = get_settings()
        budget = min(
            settings.ai_task_budget_usd,
            body.spending_limit_usd
            if body.spending_limit_usd is not None
            else settings.ai_task_budget_usd,
        )
        task = Task(
            id=str(uuid4()),
            owner_id=self.owner,
            request_key=body.idempotency_key,
            input_hash=fingerprint,
            original=body.text,
            request=data,
            status="pending",
            state={},
            budget_micros=int(budget * 1_000_000),
            created_at=now(),
            updated_at=now(),
        )
        self.db.add(task)
        try:
            # No ORM relationship links these rows: persist the parent before its audit FK.
            self.db.flush()
            event(self.db, task, "submitted")
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = self.db.scalar(
                select(Task).where(
                    Task.owner_id == self.owner, Task.request_key == body.idempotency_key
                )
            )
            if existing is None:
                raise
            if existing.input_hash != fingerprint:
                raise LoreError(
                    "idempotency_conflict", "İstek anahtarı farklı içerikle kullanıldı."
                ) from None
            return existing
        return task

    def outcome(self, task: Task) -> WorkflowOutcome:
        state = task.state
        messages = {
            "blocked_provider": "Yapay zekâ erişimi yapılandırılmadı; özgün fikriniz korundu.",
            "budget_exhausted": "Harcama sınırına ulaşıldı; özgün fikriniz korundu.",
            "pending_queue": "İş kuyruğuna erişilemiyor; özgün fikriniz korundu.",
            "awaiting_approval": "Öneri insan onayı bekliyor.",
            "stale_approval": "Kaynak değişti; yeni bir öneri ve onay gerekiyor.",
            "rejected": "Öneri reddedildi; özgün fikriniz korundu.",
            "dead_letter": "Deneme sınırına ulaşıldı; görev inceleme bekliyor.",
            "failed": "İşlem tamamlanamadı; özgün fikriniz korundu.",
            "completed": "İşlem tamamlandı.",
        }
        if "image" in task.request:
            messages.update(
                uncertain="Sağlayıcının yanıtı doğrulanamadı. Harcama karşılığı korunuyor.",
                generating="Görsel üretiliyor.",
                publishing="Görsel kasaya kaydediliyor."
                if not task.error
                else "Kasa kaydı kesildi. Görevi kontrol edin.",
                cancelled="Görsel isteği iptal edildi.",
                stale="Görsel planı güncelliğini yitirdi. Kaynakları yeniden inceleyin.",
                failed="Görsel kaydedilemedi. Yeni bir istekten önce harcamayı kontrol edin.",
            )
        return WorkflowOutcome(
            task_id=task.id,
            status=task.status,
            original=task.original,
            intent=state.get("intent"),
            corrected_text=state.get("corrected_text"),
            sources=state.get("sources", []),
            findings=state.get("findings", []),
            proposal=state.get("proposal"),
            image_brief=state.get("image_brief"),
            image_id=state.get("image_id"),
            entity_id=state.get("entity_id"),
            error=task.error,
            message=messages.get(task.status, "İşlem durumu kaydedildi."),
        )

    def validate_sources(self, proposal: dict[str, Any]) -> None:
        lore = LoreService(self.db, self.owner)
        for source in proposal["sources"]:
            item, raw = lore.read_entity(source["entity_id"])
            if item["revision"] != source["revision"] or checksum(raw) != source["checksum"]:
                raise LoreError("stale_approval", "Kaynak değişti; yeni öneri gerekiyor.")
        if proposal["operation"] == "update":
            item, raw = lore.read_entity(proposal["entity_id"])
            if (
                item["revision"] != proposal["expected_revision"]
                or checksum(raw) != proposal["expected_checksum"]
            ):
                raise LoreError("stale_approval", "Kayıt değişti; yeni öneri gerekiyor.")

    def decide(self, approval_id: str, body: ApprovalDecision) -> Task:
        approval = self.db.scalar(
            select(Approval)
            .where(Approval.id == approval_id, Approval.owner_id == self.owner)
            .with_for_update()
        )
        if not approval:
            raise LoreError("not_found", "Onay bulunamadı.", 404)
        task = self.task(approval.task_id)
        if (
            approval.proposal_hash != body.proposal_hash
            or digest(approval.proposal) != body.proposal_hash
        ):
            raise LoreError("proposal_conflict", "Öneri değişti; yeniden inceleyin.")
        if approval.status != "pending":
            raise LoreError("decision_final", "Onay kararı zaten kaydedildi.")
        if body.decision == "approve":
            try:
                self.validate_sources(approval.proposal)
            except LoreError:
                approval.status, task.status = "stale", "stale_approval"
                event(self.db, task, "approval_stale", approval_id=approval.id)
                self.db.commit()
                raise
        approval.status = "approved" if body.decision == "approve" else "rejected"
        approval.decided_at = now()
        task.status = "approved" if body.decision == "approve" else "rejected"
        if body.decision == "approve":
            task.attempts = 0  # One bounded publication retry window per immutable decision.
        event(
            self.db,
            task,
            "approval_" + approval.status,
            approval_id=approval.id,
            proposal_hash=body.proposal_hash,
        )
        self.db.commit()
        return task
