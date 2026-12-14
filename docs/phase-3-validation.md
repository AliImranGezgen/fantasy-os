# Phase 3 validation

## Local evidence (2026-12-13)

- `backend/.venv/bin/pytest -q`: **93 passed, 3 skipped**. The skips explicitly
  require isolated PostgreSQL/pgvector and Redis services; they are not passes.
- Ruff check and formatting: passed. `mypy app`: passed, 27 source files.
- Frontend ESLint and TypeScript checks: passed. The production build could not
  bind a subprocess port under the managed macOS sandbox, including an escalated
  retry. Local browser regression therefore remains unverified for this change.
- Actionlint 1.7.12: passed (ShellCheck unavailable). Compose YAML parsing and
  static provider-key/network boundaries passed; this is not a container run.
- New CI smoke scripts compiled successfully. Docker is unavailable locally.

Runtime tests cover Turkish corrections with deterministic provider fixtures,
fictional names, draft creation/provenance, existing-entity approval, rejection,
stale target/source revisions, duplicates, cited canon/timeline findings, missing
references, prompt-injection boundaries, owner isolation, provider timeout/rate
limits, budget accounting, cache revision isolation, restart/repeated delivery,
CSRF, queue failure after approval and crash after writer commit. A source-change
regression checks again inside the writer boundary; approved publication failures
have a bounded retry window.

## CI gates

[CI run 49094650423](https://github.com/AliImranGezgen/fantasy-os/actions/runs/49094650423)
passed all three jobs on implementation commit `5fc2d25`:

- **88 backend tests passed**, with actual PostgreSQL/pgvector and Redis; no skips.
  Migration upgrade/drift/downgrade/upgrade passed. PostgreSQL checkpoint restart,
  concurrent budget reservation and real RQ processing passed.
- Frontend lint, types, production build and **6 desktop/mobile browser tests**
  passed on Ubuntu CI.
- Container build, Compose/Caddy validation, health/readiness, real worker,
  private vault permissions/persistence, provider-key isolation, runtime original
  preservation/idempotency after API/worker recreation and **6 real-authentication
  browser tests** passed.

The first CI run exposed a PostgreSQL foreign-key insert-order defect: the
submission audit could precede the task row. The task is now flushed first in the
same transaction, and runtime unit fixtures enable SQLite foreign keys. The
subsequent complete CI run above verifies the fix; the failed run is not counted
as successful evidence.

## Subsequent review hardening

Automated PR review identified a stale-ORM race in resume/enqueue: an API request
could overwrite a worker's completed or interrupted status. Enqueue and queue-error
transitions now use atomic SQL predicates against the current database status,
then refresh the ORM object. Eight regressions cover completed, awaiting-approval,
rejected and dead-letter states with Redis available and unavailable. The local
93-test result above includes these regressions. The linked 88-test CI run predates
this hardening; current candidate CI is attached to [PR #3](https://github.com/AliImranGezgen/fantasy-os/pull/3).

No live OpenAI calls, real-author vault access, production deployment, resource
benchmark or backup-restore exercise was performed. Fake provider tests establish
workflow enforcement, not the language quality or truthfulness of a live model.

## Focused final review (2026-12-14)

Reviewed the enqueue SQL predicates, session advisory execution lock, immutable
approval decisions/proposal hashes, publication source checks, conservative
provider reservations, owner-scoped retrieval and checkpoint/migration contract.
The reported stale-resume overwrite is guarded on both enqueue and Redis-error
paths. Added a real PostgreSQL scenario with two independent API-like sessions
holding stale snapshots before another transaction completes, interrupts, rejects
or dead-letters the task. Both concurrent resumes must preserve that state and
the original input, and enqueue no additional job.

Local focused checks: 45 passed, 1 explicit PostgreSQL/Redis skip; Ruff and mypy
passed. The expanded PostgreSQL case runs in PR CI. Baseline commit `c72f5e4`
passed all CI jobs (96 backend and two sets of 6 browser tests) in
[run 49095293259](https://github.com/AliImranGezgen/fantasy-os/actions/runs/49095293259).
Final-candidate CI and the requested fresh Codex review are recorded on PR #3.

The fresh review identified a second race between the graph's waiting-state commit
and an approval decision followed by a Redis failure. The approval node now locks
and refreshes the same approval row as the decision endpoint before inspecting its
status. The PostgreSQL regression starts a concurrent decision at the worker's
waiting-state commit, verifies serialization, forces enqueue failure, and requires
the durable `approved` decision / `pending_queue` task to resume successfully from
a new checkpointer. Local full regression after this fix: 93 passed, 3 infrastructure
skips; lint, formatting and types passed. CI must verify the real lock behavior.
