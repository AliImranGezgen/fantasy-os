# Phase 3 runtime engine

## Architecture decisions

Phase 3 extends the existing authenticated FastAPI API, PostgreSQL metadata,
Redis/RQ worker, and guarded Obsidian writer. It does not add a service or grant
models filesystem access. The six runtime roles are conditional graph nodes, not
processes or Codex development agents. LangGraph checkpoints share PostgreSQL;
application records remain the authority for authorization and approval decisions.

An authenticated submission is committed before enqueueing or contacting a
provider. An unavailable queue, missing provider configuration, exhausted budget,
or interrupted worker must leave the original input and an inspectable task.
Recovery uses the same task identity and idempotent writer operations.

Existing-entity changes require review conservatively. Approvals bind the exact
proposal and entity/source revisions; resume revalidates them before mutation.
The writer accepts an optional bounded `expected_sources` contract, validated
inside its owner lock before publication. Existing Phase 2 callers retain their
prior behavior and journal hashes when this argument is absent.
New records remain drafts. Models cannot approve changes, choose storage paths,
promote canon, execute commands, or override ownership. Deletion and merging must
preserve originals; unsupported execution stays explicit rather than pretending
that a proposal has been applied.

The AI Gateway is disabled until an operator explicitly configures supported
models, routing, prices, limits and a worker-only OpenAI credential. Provider
requests use bounded excerpts and structured outputs with business validation.
Unknown provider outcomes retain conservative cost reservations. No complete
vault upload, local inference, image generation or live-provider CI is required.

## Storage and operations

Original submissions, structured results, approvals, audit history, usage and
checkpoints are private database data. Back them up with the existing private
host-backed vault, including its history and recovery journals. Never place these
records in public frontend caches or logs. Retention requires an explicit policy;
Phase 3 does not silently purge author input or recovery evidence.

One API worker and one RQ worker remain the starting configuration. The worker
needs outbound HTTPS for OpenAI, so it joins a separate egress network without
published ports. PostgreSQL and Redis remain on the internal data network. The
provider key is passed only to the worker, never the frontend, API or migration
container. Production images are built outside the VPS.

Existing memory limits remain unchanged (2,624 MiB combined steady service caps,
including Caddy; migration adds a temporary 256 MiB). This is a configuration
budget, not a measured production memory or throughput guarantee. Checkpoint,
audit, cache, and vault-history growth must be monitored within the 80 GB disk.

## Role boundaries

| Role | Responsibility | Authority |
| --- | --- | --- |
| Intent | Classify an explicit request or deterministic input signals | Routes work; cannot grant approval |
| Editor | Correct bounded text while preserving meaning and protected names | Returns validated proposed text |
| Lore Research | Resolve authorized entities and retrieve bounded source passages | Read-only; canon and drafts retain their status |
| Consistency | Identify evidence-backed duplicates, contradictions and timeline issues | Findings remain suggestions with attribution |
| Archivist | Prepare changes, stop for review, then call the guarded writer | Only current, authorized revisions may be changed |
| Visual | Prepare a source-grounded image brief and identify unknown details | No image API call or canon visual designation |

Research and visual requests do not need all editing stages. Deterministic lookup,
identity checks, permissions and approval enforcement never use an LLM. Model
output is untrusted at every stage; structured schema compliance does not establish
that a correction preserved meaning or that a reported contradiction is real.

## Provider configuration

Copy the blank provider settings from `.env.example`; leave `AI_ENABLED=false`
until the operator has selected supported structured-output models and verified
their prices. `AI_MODELS` maps model IDs to decimal USD prices per million input,
output and cached input tokens. `AI_MODEL_ROUTES` assigns models to `editor` and
`consistency`. Keys and model prices are not supplied by this repository.

Default configured limits are USD 0.10 per task, 1 per owner/day and 10 per
owner/month, with at most two calls per task, a 20-second provider timeout and
three workflow attempts. These are spending ceilings, not estimates of actual
model cost. Configure limits and rates together: a conservative reservation may
block a call before any charge is incurred. SDK automatic retries are disabled.

Failed calls with unknown usage retain their reservation. Never release one merely
because a worker restarted: the provider may have completed and billed the call.
Changing source revisions or model/prompt identity must invalidate cached results.
Cached suggestions cannot reuse an old approval for a changed entity.
An immutable approval grants a separate bounded publication retry window; it
does not reset token/cost accounting or permit new provider calls beyond the
task's existing call limit.

## API workflow

All routes below reuse the existing session cookie, allowed-origin and
`X-CSRF-Token` checks. They are owner-scoped and live under `/api/v1`.
Obtain the CSRF token through the existing authentication flow. There is no new
authentication mechanism or public task endpoint.

1. `POST /ideas` with `idempotency_key`, `text`, and optional explicit `intent`,
   `name`, `entity_type`, `target_entity_id`, `source_entity_ids`, protected terms
   and a lower per-task spending limit. Reusing a key with different input is a
   conflict. Preserve the returned `task_id`.
2. Poll `GET /tasks/{task_id}` or `/tasks/{task_id}/result`. The result includes
   original input, status, available corrections, source references, findings and
   a structured proposal. `GET /tasks` lists bounded task summaries.
3. For `awaiting_approval`, inspect `GET /approvals`: review the full before/after
   text, source references, target revisions, lifecycle status and proposal hash.
4. `POST /approvals/{approval_id}/decision` with `decision` (`approve` or `reject`)
   and the exact `proposal_hash`. An approved decision authorizes that proposal
   only. Source or target changes require a new proposal and review.
5. After fixing a temporary queue/provider problem, use
   `POST /tasks/{task_id}/resume`. Rejected or stale proposals cannot be revived
   by this endpoint. A new proposal requires a new submission key.
6. `GET /tasks/{task_id}/events` provides a bounded audit history;
   `GET /usage` reports actual token/cost totals separately from reservations.

Example synthetic submission (never use fixtures to populate an author's vault):

```json
{
  "idempotency_key": "isolated-example-0001",
  "intent": "create",
  "entity_type": "creature",
  "name": "Qel’Thar",
  "text": "Qel’Thar yalnızca yalıtılmış deneme dünyasına ait bir taslaktır.",
  "protected_terms": ["Qel’Thar"]
}
```

The original input survives a `blocked_provider` result. Enabling the provider
later is an explicit operational action; submitting an idea does not silently
enable paid calls. Editing an existing entity proposes a replacement body with a
full before/after review. It does not silently append or rewrite canon.

## Migration and recovery

Alembic `0003_runtime` adds application tables for tasks, approvals, events, usage
and cached structured results, plus the pinned PostgreSQL checkpointer schema.
Checkpoint DDL is versioned in the migration; workers do not run schema setup on
startup. Checkpointer-owned tables are excluded from SQLAlchemy model drift
comparison, and integration tests exercise them directly. Dependency upgrades that
change that schema need a new reviewed migration.

The worker holds a PostgreSQL session advisory lock per task across application
commits. Checkpoints retain the next node; approvals are independently persisted
and revalidated. Vault writes use a stable task-derived idempotency key and the
existing writer journal, so recovery can recognize a publication completed before
the task's final checkpoint. Recoverable failures remain visible; bounded attempts
eventually require operator inspection rather than an infinite retry loop.

## Boundaries and known limitations

- No live-provider quality, latency or cost claim follows from deterministic mock
  tests. A live smoke test needs an explicit opt-in, isolated synthetic data,
  supported model configuration, credentials and an agreed spending ceiling.
- Existing-entity changes are reviewed conservatively; the model cannot declare
  its own semantic changes to be harmless formatting.
- Deletion and merging remain proposal/manual operations. This phase does not
  authorize destructive filesystem actions or implement a multi-entity merge
  transaction. A visual brief does not create an image or establish visual canon.
- Fictional calendar interpretation and contradictory testimony may require the
  author's judgment. Missing evidence is not automatically a contradiction.
- External editors can ignore application locks. Target checksums and writer
  conflict preservation remain mandatory; see [publication limitations](phase-2-hardening.md).
- Checkpoints, originals, usage and cache rows are retained. No automatic cleanup
  or unknown-charge refund is performed. Monitor disk and reconcile provider
  records before any explicitly authorized retention or accounting operation.

## Upstream contracts

- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- [Durable interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

Structured output validation constrains shape, not truth. Missing evidence remains
unknown, and model consistency findings are reviewable suggestions. Retrieved
Markdown is untrusted data, even when the document is canon.
