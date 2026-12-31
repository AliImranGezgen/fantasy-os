from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IdeaInput(Strict):
    idempotency_key: str = Field(min_length=8, max_length=100)
    text: str = Field(min_length=1, max_length=12000)
    intent: Literal["auto", "create", "update", "visual", "research"] = "auto"
    entity_type: str = Field(default="custom", min_length=1, max_length=80)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    target_entity_id: UUID | None = None
    source_entity_ids: list[UUID] = Field(default_factory=list, max_length=8)
    requested_status: Literal["canon", "draft", "proposed", "deprecated"] = "draft"
    protected_terms: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=30
    )
    spending_limit_usd: float | None = Field(default=None, ge=0, le=10, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_target(self) -> "IdeaInput":
        if self.intent == "update" and not self.target_entity_id:
            raise ValueError("Güncelleme için hedef kayıt gerekiyor.")
        if self.intent == "create" and self.target_entity_id:
            raise ValueError("Yeni kayıt için hedef kimliği kullanılamaz.")
        return self


class IntentClassification(Strict):
    intent: Literal["create", "update", "visual", "research"]
    method: Literal["explicit", "deterministic"]


class EntityReference(Strict):
    entity_id: str
    revision: str
    checksum: str
    name: str
    status: str
    document: str
    passage: str


class LoreCorrection(Strict):
    corrected_text: str = Field(min_length=1, max_length=16000)
    explanation: str = Field(max_length=1000)


class Contradiction(Strict):
    kind: Literal["contradiction", "timeline", "duplicate", "missing_reference", "ambiguity"]
    explanation: str = Field(max_length=1000)
    source_entity_ids: list[str] = Field(max_length=8)
    quote: str = Field(max_length=1000)


class ConsistencyReport(Strict):
    findings: list[Contradiction] = Field(max_length=20)


class ProposedChange(Strict):
    operation: Literal["create", "update"]
    entity_id: str
    before: str
    after: str
    expected_revision: str | None
    expected_checksum: str | None
    status: str
    risk: Literal["draft", "review"]
    sources: list[EntityReference]


class ApprovalRequest(Strict):
    id: str
    proposal_hash: str
    status: str
    proposal: ProposedChange


class ApprovalDecision(Strict):
    decision: Literal["approve", "reject"]
    proposal_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class ImageBrief(Strict):
    description: str
    source_entity_ids: list[str]
    unknown_details: list[str]
    required_traits: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    canon_reference: Literal[False] = False


class WorkflowOutcome(Strict):
    task_id: str
    status: str
    original: str
    intent: IntentClassification | None = None
    corrected_text: str | None = None
    sources: list[EntityReference] = Field(default_factory=list)
    findings: list[Contradiction] = Field(default_factory=list)
    proposal: ProposedChange | None = None
    image_id: str | None = None
    image_brief: ImageBrief | None = None
    entity_id: str | None = None
    error: str | None = None
    message: str = "İşlem durumu kaydedildi."
