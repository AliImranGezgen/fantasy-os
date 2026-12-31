from datetime import datetime
from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import case, func, select

from app.config import get_settings
from app.lore.api import service as lore_dependency
from app.lore.document import LoreError, parse
from app.lore.service import now
from app.runtime.models import Approval, Event, Task, Usage
from app.runtime.schemas import ApprovalDecision, IdeaInput, WorkflowOutcome
from app.runtime.service import RuntimeService
from app.runtime.tasks import enqueue
from app.speech.models import SpeechJob

router = APIRouter(prefix="/api/v1", tags=["runtime"])


def service(request: Request) -> Any:
    for lore in lore_dependency(request):
        yield RuntimeService(lore.db, lore.owner)


Service = Annotated[RuntimeService, Depends(service)]


@router.post("/ideas", status_code=202, response_model=WorkflowOutcome)
def submit(body: IdeaInput, svc: Service) -> WorkflowOutcome:
    task = svc.submit(body)
    if task.status == "pending":
        enqueue(svc.db, task)
    return svc.outcome(task)


@router.get("/tasks")
def tasks(
    svc: Service, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)
) -> dict[str, Any]:
    rows = svc.db.scalars(
        select(Task)
        .where(Task.owner_id == svc.owner)
        .order_by(Task.created_at.desc(), Task.id)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [
            {"task_id": t.id, "status": t.status, "created_at": t.created_at} for t in rows[:limit]
        ],
        "has_more": len(rows) > limit,
    }


@router.get("/tasks/{task_id}", response_model=WorkflowOutcome)
@router.get("/tasks/{task_id}/result", response_model=WorkflowOutcome)
def result(task_id: UUID, svc: Service) -> WorkflowOutcome:
    return svc.outcome(svc.task(str(task_id)))


@router.post("/tasks/{task_id}/resume", status_code=202, response_model=WorkflowOutcome)
def resume(task_id: UUID, svc: Service) -> WorkflowOutcome:
    task = svc.task(str(task_id))
    enqueue(svc.db, task)
    return svc.outcome(task)


@router.get("/tasks/{task_id}/events")
def events(
    task_id: UUID,
    svc: Service,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100000),
) -> dict[str, Any]:
    svc.task(str(task_id))
    rows = svc.db.scalars(
        select(Event)
        .where(Event.owner_id == svc.owner, Event.task_id == str(task_id))
        .order_by(Event.created_at, Event.id)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [
            {"kind": e.kind, "details": e.details, "created_at": e.created_at} for e in rows[:limit]
        ],
        "has_more": len(rows) > limit,
    }


def creation_metadata(proposal: dict[str, Any]) -> dict[str, str] | None:
    # Project the validated header separately so the signed-off payload stays unchanged.
    if proposal["operation"] != "create":
        return None
    try:
        meta = parse(proposal["after"].encode()).metadata
    except LoreError:
        return None
    if meta is None or str(meta.id) != proposal["entity_id"]:
        return None
    return {"name": meta.name, "entity_type": meta.type}


@router.get("/approvals")
def approvals(
    svc: Service, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)
) -> dict[str, Any]:
    rows = svc.db.scalars(
        select(Approval)
        .where(Approval.owner_id == svc.owner)
        .order_by(Approval.created_at.desc(), Approval.id)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [
            {
                "id": a.id,
                "task_id": a.task_id,
                "proposal_hash": a.proposal_hash,
                "status": a.status,
                "proposal": a.proposal,
                "creation": creation_metadata(a.proposal),
            }
            for a in rows[:limit]
        ],
        "has_more": len(rows) > limit,
    }


@router.post("/approvals/{approval_id}/decision", response_model=WorkflowOutcome)
def decision(approval_id: UUID, body: ApprovalDecision, svc: Service) -> WorkflowOutcome:
    task = svc.decide(str(approval_id), body)
    enqueue(svc.db, task)
    return svc.outcome(task)


@router.get("/usage")
def usage(
    svc: Service, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)
) -> dict[str, Any]:
    rows = svc.db.execute(
        select(
            Usage.status,
            func.count(Usage.id),
            func.sum(Usage.input_tokens),
            func.sum(Usage.output_tokens),
            func.sum(Usage.cached_tokens),
            func.sum(Usage.cost_micros),
            func.sum(Usage.reserved_micros),
        )
        .where(Usage.owner_id == svc.owner)
        .group_by(Usage.status)
    ).all()
    settings = get_settings()
    day = now().replace(hour=0, minute=0, second=0, microsecond=0)
    complete = Usage.status == "complete"
    costs = (
        func.sum(Usage.cost_micros).label("estimated_cost_micros"),
        func.sum(case((complete, 0), else_=Usage.reserved_micros)).label("reserved_cost_micros"),
    )

    def period(start: datetime, limit_usd: float) -> dict[str, int]:
        spent, reserved = svc.db.execute(
            select(*costs).where(Usage.owner_id == svc.owner, Usage.created_at >= start)
        ).one()
        return dict(
            limit_micros=int(limit_usd * 1e6),
            spent_micros=int(cast(Any, spent) or 0),
            reserved_micros=int(cast(Any, reserved) or 0),
        )

    # Unknown speech counts and unconfirmed calls must not be reported as zero tokens.
    def tokens(column: Any) -> Any:
        known = complete & (column >= 0)
        return case((func.count().filter(known) == func.count(), func.sum(column))).label(
            column.key
        )

    totals = (
        func.count().label("calls"),
        tokens(Usage.input_tokens),
        tokens(Usage.output_tokens),
        tokens(Usage.cached_tokens),
        *costs,
    )
    models = (
        svc.db.execute(
            select(Usage.model, *totals)
            .where(Usage.owner_id == svc.owner)
            .group_by(Usage.model)
            .order_by(Usage.model)
            .limit(100)
        )
        .mappings()
        .all()
    )
    tasks = (
        svc.db.execute(
            select(Usage.task_id, Usage.transcription_id, *totals)
            .where(Usage.owner_id == svc.owner)
            .group_by(Usage.task_id, Usage.transcription_id)
            .order_by(func.max(Usage.created_at).desc(), Usage.task_id, Usage.transcription_id)
            .offset(offset)
            .limit(limit + 1)
        )
        .mappings()
        .all()
    )
    failures: dict[str, int] = {}
    for table in (Task, SpeechJob):
        for status, count in svc.db.execute(
            select(table.status, func.count())
            .where(
                table.owner_id == svc.owner,
                table.status.in_(
                    [
                        "failed",
                        "blocked_provider",
                        "pending_queue",
                        "budget_exhausted",
                        "dead_letter",
                        "uncertain",
                        "stale",
                    ]
                ),
            )
            .group_by(table.status)
        ):
            failures[status] = failures.get(status, 0) + count
    return {
        "models": [dict(row) for row in models],
        "tasks": {"items": [dict(row) for row in tasks[:limit]], "has_more": len(tasks) > limit},
        "failures": failures,
        "budgets": {
            "task_limit_micros": int(settings.ai_task_budget_usd * 1e6),
            "image_limit_micros": int(settings.image_task_budget_usd * 1e6),
            "speech_limit_micros": int(settings.stt_task_budget_usd * 1e6),
            "daily": period(day, settings.ai_daily_budget_usd),
            "monthly": period(day.replace(day=1), settings.ai_monthly_budget_usd),
        },
        "currency": "USD",
        "unit": "microdollar",
        "items": [
            dict(
                status=r[0],
                calls=r[1],
                input_tokens=r[2],
                output_tokens=r[3],
                cached_tokens=r[4],
                actual_cost=r[5],
                reserved_cost=r[6],
            )
            for r in rows
        ],
    }
