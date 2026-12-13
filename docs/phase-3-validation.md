# Phase 3 validation

## Local evidence (2026-12-13)

- `backend/.venv/bin/pytest -q`: **85 passed, 3 skipped**. The skips explicitly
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

CI must additionally pass actual PostgreSQL/pgvector migration upgrade/drift/
downgrade/upgrade, durable PostgreSQL checkpoint interruption/resume, concurrent
budget reservation and real Redis/RQ execution. Container checks cover private
vault persistence, worker-only provider credentials, authenticated original-input
preservation with the provider disabled, and API/worker recreation. Existing
frontend build and desktop/mobile browser regressions remain required.

No live OpenAI calls, real-author vault access, production deployment, resource
benchmark or backup-restore exercise was performed. Fake provider tests establish
workflow enforcement, not the language quality or truthfulness of a live model.
