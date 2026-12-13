from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select

from app.lore.api import service as lore_dependency
from app.runtime.models import Approval, Event, Task, Usage
from app.runtime.schemas import ApprovalDecision, IdeaInput, WorkflowOutcome
from app.runtime.service import RuntimeService
from app.runtime.tasks import enqueue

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
def usage(svc: Service) -> dict[str, Any]:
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
    return {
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
