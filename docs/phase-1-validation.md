# Phase 1 validation evidence

Local checks on 2026-12-03, macOS arm64, Python 3.11.15, Node 26.7.0.
CI uses Python 3.12 and Node 24 on Ubuntu 24.04.
No VPS was accessed and no production deployment was attempted.

## GitHub Actions evidence

[Run 47291822713](https://github.com/AliImranGezgen/fantasy-os/actions/runs/47291822713)
passed on 2026-12-04 for application revision `53bf3e1`:

- Backend: 18 tests passed, Ruff and mypy passed, restricted-role migration
  upgrade/downgrade/upgrade and model-drift checks passed, pgvector required.
- Frontend: lint, TypeScript, production build, and 6 Chromium browser tests passed.
- Containers: image builds, Compose startup, API health/readiness, frontend startup,
  real RQ worker heartbeat, and 6 real-authentication browser tests passed.
- Production/development Compose parsing and containerized Caddy validation passed.

The first CI attempt failed before backend tests because the runner misparsed a
single-quoted service health command. Double-quoted arguments corrected the failure;
the run above verifies the fix.

## Local evidence

| Check | Actual local result |
| --- | --- |
| Backend pytest, including real PostgreSQL/Redis integration | 18 passed; no skips when explicit test URLs supplied |
| Migration upgrade → model-drift check → downgrade → upgrade | Passed on disposable PostgreSQL 16.15 as restricted app role |
| Ruff lint and formatting | Passed |
| mypy | Passed, 11 application source files |
| Frontend production build | Passed; standalone server starts successfully |
| ESLint and TypeScript | Passed |
| Playwright with mocked API | 6 passed across desktop and Pixel 7 viewport |
| Playwright with real API/PostgreSQL/Redis | 6 passed: login failure/success, reload, CSRF rejection, logout/revocation, unauthenticated redirect, responsive layout, manifest and offline cache policy |
| Live API health/readiness | Both returned HTTP 200 with status ok |
| Actual RQ background worker | Started and completed the bounded heartbeat task |
| Caddy 2.11.9 configuration | Native `caddy validate` passed; no TLS certificate issuance tested |
| Compose production/development | Parsed and validated against official Compose schema; production has no build directives or DB/Redis/API published ports |
| GitHub Actions syntax | actionlint 1.7.12 passed (ShellCheck integration disabled because unavailable) |
| npm dependency audit at installation | No reported vulnerabilities |

Browser tests used Chromium with a real standalone Next server. Login and dashboard
screenshots were inspected for desktop/mobile layout. The keyboard-test screenshot
intentionally shows the visible skip-to-content link. Browser screenshots/traces and
synthetic account data are ignored and not committed.

Initial failures corrected during development: sandbox restrictions on Turbopack
and PostgreSQL startup; pytest import path; one redundant mypy cast; asynchronous
React effect linting; YAML quote escaping; an ambiguous browser alert locator; and
standalone asset copying/startup. Checks above refer to corrected code.

Known test-environment warning: current Starlette TestClient deprecates its httpx
adapter in favor of httpx2. Tests pass; this does not affect the production API.
Playwright also emits an environment color warning, with no test failure. ESLint
9.39.5 is pinned to match the current Next lint plugins; npm marks it deprecated.
ESLint 10 was evaluated but produced incompatible plugin peer requirements, so it
was not retained. This development-tool update remains dependent on upstream plugins.

## Verification limits

Docker is absent on this Mac; container execution was verified in Ubuntu CI as
recorded above. Native PostgreSQL did not have pgvector installed; the extension
was verified in CI. Compose execution used the development override. Production
network isolation and memory-limit enforcement have not received dedicated runtime
tests; configuration checks alone do not prove those properties.

The browser checks do not prove Safari/Firefox compatibility, physical-device PWA
installation, HTTPS cookie transport, or production certificate renewal. No VPS load
test, backup/restore rehearsal, or external penetration test has run. Resource values
are configured limits, not measured production capacity.

The backend/frontend specialist calls reached an account usage limit before writing
code. The lead completed implementation directly using the agreed specialist contracts;
no additional agents were spawned and no agent output was counted as a passing test.
