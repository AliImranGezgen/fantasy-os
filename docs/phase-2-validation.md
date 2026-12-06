# Phase 2 validation evidence

All fixtures are synthetic. No author vault, production database, external AI
provider, VPS or Syncthing instance is used.

## Completed local checks

- Backend: 48 tests passed, 2 infrastructure-dependent tests skipped; Ruff,
  formatting and mypy (19 application files) passed. Alembic offline SQL generation
  passed; this does not prove migration execution. Starlette emits the existing
  httpx TestClient deprecation warning without test failures.
- Preservation/security tests include database commit failure and idempotent
  recovery, a racing external replacement, concurrent writers, stale restoration,
  canon approval, owner isolation, traversal/symlink/FIFO rejection, duplicate YAML,
  preview preservation and duplicate identity conflicts.
- Existing frontend ESLint and TypeScript checks passed.
- Existing Playwright regression: 6 tests passed (desktop and mobile Chromium).
  The first sandboxed launch was denied permission to bind port 3000; the permitted
  rerun passed. These tests use the existing mocked-auth configuration.
- GitHub Actions syntax: actionlint passed with ShellCheck integration disabled
  because ShellCheck is not installed.
- Compose YAML and targeted bind-storage, published-port, read-only-root and
  unchanged API/worker memory-limit assertions passed.

## Successful integration gate

[Run 47637447231](https://github.com/AliImranGezgen/fantasy-os/actions/runs/47637447231)
passed all three jobs on 2026-12-06 for application revision `f015cac`:

- 50 backend tests passed with real PostgreSQL/pgvector and Redis; no skips.
- Migration upgrade → model-drift check → downgrade → upgrade passed, including
  `0002_lore`; no schema drift was detected.
- Frontend lint, types, production build and 6 browser tests passed.
- Container builds/startup, health/readiness and actual worker heartbeat passed.
- Private shared host-backed storage, ownership/permissions and API/worker memory
  caps passed runtime checks.
- Authenticated lore create/rename/search, source attribution and canon isolation
  passed; the existing RQ worker completed queued lore reindexing.
- Lore remained available after API container recreation; all 6 real-container
  authentication/browser regression tests passed.

Docker is not installed on the development Mac; Ubuntu CI is the container test
boundary. Physical-device PWA installation, production TLS, production capacity
and production backup restoration remain unverified.

## Security review findings and residual limits

Addressed before handoff: special-file reads are nonblocking and reject nonregular
files; path traversal and symlink components are rejected through descriptor-relative
opens; locks, directory traversal and total scan bytes are bounded. Metadata queries
defer document bodies/vectors. Code examples, escaped links and comments are excluded
from relationship extraction. Owner/status filtering and revision-bound canon approval
have negative tests. Changed tracked files passed a private-key/provider-token pattern
scan; this is not a claim that a scanner proves security.

First CI run `47635123246`: 47 backend tests and migration upgrade/check/downgrade/upgrade
passed on real PostgreSQL/pgvector. Private bind-mount permissions, memory caps,
authenticated lore create/rename/search and persistence after API recreation passed.
One of six real-container browser tests then hit the shared synthetic account's
login limit (HTTP 429). The lore smoke test now uses a separate account; authentication
limits were not weakened. A later run verifies this correction and adds queued
lore indexing on the real RQ worker.

No-clobber publication has a brief absent-path interval; no claim of uninterrupted
atomic replacement is made. Noncooperating external editors can bypass application
locks. Recovery is exercised with injected failures, not machine power loss.
Production backup/restore, VPS load and live Syncthing races remain untested.

The added queued-reindex smoke exposed a cold-process model-registration bug in
run `47636966633`: backend tests (48) and migration checks passed, but the RQ task
could not resolve the users-table foreign key. Explicit model registration and a
fresh-interpreter regression test address this. Failed worker scans now record an
explicit failed indexing state; database parameter logging is suppressed.
