# Phase 2 validation evidence

All fixtures are synthetic. No author vault, production database, external AI
provider, VPS or Syncthing instance is used.

## Completed local checks

- Backend: 45 tests passed, 2 infrastructure-dependent tests skipped; Ruff,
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

## Pending validation

Real PostgreSQL/pgvector migrations and container execution will be recorded after CI.
Docker is not installed on the development Mac; Ubuntu CI is the container test
boundary. Physical-device PWA installation, production TLS, production capacity
and production backup restoration are not part of this local validation.
