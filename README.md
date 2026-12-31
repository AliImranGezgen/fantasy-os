# Fantasy OS

Private worldbuilding application. Phase 1 provides authentication, a Turkish
responsive workspace, PostgreSQL, Redis/RQ and development/production packaging.
Phase 2 adds a deterministic Obsidian lore API with private Markdown storage,
revision-aware mutations, import previews and rebuildable retrieval metadata.
Phase 3 adds conditional runtime agents, preserved idea submissions and durable
human approvals. [Phase 4](docs/phase-4-mobile-ui.md) adds the Turkish mobile atlas,
offline idea capture and optional voice transcription. [Phase 5](docs/phase-5.md) adds
lore-grounded image briefs, private references and reviewed image generation.
Provider access is opt-in.

## Development

Requirements: Python 3.11–3.13 (CI/container: 3.12), uv 0.12+, Node 24 LTS and npm.
Docker Compose v2 is optional for native development and required for the container path.
Do not connect the development configuration or tests to production databases.

### Container development

```sh
cp .env.example .env
# Fill the three password values with separate outputs of: openssl rand -hex 32
# Keep DOMAIN=localhost and the development image tags.
# Prepare a private, empty host directory writable by container UID/GID 10001.
# Set VAULT_HOST_PATH to its absolute path; see docs/phase-2-lore-engine.md.
docker compose -f compose.yaml -f compose.dev.yaml up --build -d --wait
docker compose exec api python -m app.cli create-user --email you@example.com --display-name 'Adınız'
```

The CLI prompts for a 12–128 character password and confirmation without echoing it.
Open <http://localhost:3000>. Registration and password-reset endpoints are deliberately absent.
The development override binds API, frontend, PostgreSQL and Redis to loopback only.
This path uses production builds for reproducibility; use native development for hot reload.

### Native development (macOS/Linux)

Start a dedicated PostgreSQL 16+ database and Redis. Use the bootstrap SQL in
`infra/postgres/init.sql` as the database administrator on an **empty `fantasy`
database**, with `FANTASY_DB_PASSWORD` supplied in the process environment.
It creates the restricted application role/schema and pgvector extension.
The database server must have pgvector installed for the Phase 2 migration.
Isolated unit tests can run without it, but do not validate vector support.

```sh
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local
# Fill backend/.env with the development database/Redis URLs.
# Create a private empty directory and set an absolute VAULT_ROOT in backend/.env.
cd backend
uv sync --locked --dev
uv run alembic upgrade head
uv run python -m app.cli create-user --email you@example.com --display-name 'Adınız'
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers --no-access-log
```

In separate terminals:

```sh
cd backend && uv run python -m app.worker
cd frontend && npm ci && npm run dev
```

Use **http://localhost:3000** (the configured allowed origin). The Next server proxies
`/api` to the server-only `API_INTERNAL_URL`; it never exposes database or Redis URLs.
Use `npm run build && npm start` for the standalone production frontend, including PWA checks.

## Checks

```sh
cd backend
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest -q

cd ../frontend
npm ci
npm run lint
npm run typecheck
npm run build
npx playwright install chromium
npm test
```

Backend tests use isolated SQLite/fakeredis by default, with PostgreSQL/Redis
integration skipped unless both `TEST_DATABASE_URL` and `TEST_REDIS_URL` point to
explicit disposable services. Run `alembic upgrade head` there first. Set
`REQUIRE_PGVECTOR=1` to require installed vector support. Integration tests insert
and remove their own uniquely named records/jobs; migration downgrade tests destroy
schema and must only run against an empty disposable database.

Playwright defaults to mocked auth responses, with desktop/mobile viewport checks.
For a **disposable** real backend, create the synthetic account using
`uv run python < ../scripts/seed_test_user.py` from `backend/`, then run
`E2E_REAL_API=1 npm test`. The seed refuses production mode and existing accounts.
`E2E_EXTERNAL_SERVER=1` uses an already-running frontend instead of starting one.
Never use the synthetic account in a persistent or publicly exposed deployment.

CI runs backend checks and PostgreSQL/pgvector/Redis integration, frontend checks
and browser tests, and a separate full container build/authentication test on Ubuntu 24.04.
It does not deploy. See [architecture and operations](docs/phase-1-foundation.md)
and [validation evidence](docs/phase-1-validation.md).
Phase 2 storage/API contracts and validation are documented in
[the lore engine guide](docs/phase-2-lore-engine.md) and
[Phase 2 evidence](docs/phase-2-validation.md).
See [the runtime engine guide](docs/phase-3-runtime-engine.md) for Phase 3 role
boundaries, provider configuration, spending controls and operational limitations.
Actual local and CI results are recorded in [Phase 3 validation](docs/phase-3-validation.md).
