# Phase 1 architecture and operations

## Decisions and boundaries

FastAPI uses synchronous SQLAlchemy 2 sessions and psycopg: one API process, a small
connection pool (3 plus 2 overflow), and bounded Redis connections (10). PostgreSQL
owns users and revocable sessions. Alembic owns schema changes; an explicit one-shot
migration service completes before API/worker startup. PostgreSQL bootstrap installs
pgvector using admin privileges; the application role is neither superuser nor role/database creator.
Its schema is `app`; vector types/functions live in `public`. No embedding calls or
vector tables exist yet.

A single RQ worker uses JSON serialization, a 120-second default timeout, and bounded
job/result retention. The initial operational heartbeat task can be queued through
`app.jobs.enqueue_heartbeat`; it is not a public endpoint. Queue insertion uses a Redis
lock and a configured capacity limit. No scheduler, lore workflows, AI providers,
local inference, or speculative task abstractions are included.

Next.js App Router/TypeScript/Tailwind provides `/login` and `/dashboard`. Dashboard
content waits for authenticated `/api/auth/me`; a static shell contains no user data.
All visible app labels are Turkish. The API client uses same-origin cookies, with
CSRF state kept in memory. The runtime-only Next API proxy supports only the current
foundation endpoints; production Caddy routes `/api/*` directly to FastAPI.

The PWA manifest, original local icons, service worker registration, and static offline
page establish installability. The service worker caches only its explicit public-asset
allowlist. API responses and navigation HTML are never stored. Offline navigation shows
a connection message, not a cached account screen. Full offline world editing is not Phase 1.
Browser-specific install prompts, Safari and real-device installation remain separate checks.

## Authentication and security

- Users are created through an operator CLI, with hidden password entry. There is no
  default administrator or public signup endpoint. Email addresses are canonicalized
  case-insensitively and unique; passwords are Argon2id hashes (32 MiB, one lane).
- Login issues a random opaque token in an HttpOnly, SameSite=Lax cookie. Only its
  SHA-256 hash is stored, with a configurable absolute expiry (12 hours by default).
  Production always uses Secure cookies. Reauthentication rotates/revokes the old
  browser session. Logout revokes the database record and expires the cookie.
- Login/logout require an exact allowed Origin. Logout additionally requires a
  session-bound CSRF token. Disabled users and expired sessions are rejected.
  Credentials have generic failure messages; invalid request bodies are not echoed.
- Redis enforces per-account (5 per 5 minutes by default) and global (60/minute)
  login limits and fails closed. Two concurrent password checks cap hashing memory.
  These conservative limits fit a private application; account/global denial of service
  remains possible and should be monitored. The app does not trust forwarded client IPs.
- Production settings reject unauthenticated/short-password DB and Redis URLs, HTTP
  origins and wildcard hosts. Use independently generated URL-safe hex passwords.
  Only the edge proxy exposes production ports; database and Redis use an internal network.
- API responses use no-store. Structured request logs contain generated request IDs,
  method, status and timing; no bodies, email addresses, cookies or query strings.
  Caddy access logging and Uvicorn access logging are disabled to avoid accidental leaks.
- Authentication is a foundation, not an external security certification. MFA,
  password-reset delivery, account recovery, a nonce-based CSP, and a user management
  interface are not provided. Operator recovery must be designed before broader access.

## Development vs production

`compose.yaml` is production-oriented and contains **no build directives**. It expects
prebuilt backend/frontend images through `BACKEND_IMAGE` and `FRONTEND_IMAGE`.
`compose.dev.yaml` explicitly adds builds, HTTP development settings and loopback ports.
Never include the development override on the VPS. Environment files are ignored;
examples contain no working production credentials.

The `edge` profile starts Caddy with automatic HTTPS for `DOMAIN` and `ACME_EMAIL`.
TLS issuance needs real DNS, reachable ports 80/443 and a persistent Caddy volume;
no certificate was issued and no VPS was contacted in this phase.

The manual `Build release images` GitHub workflow runs only on `main`, builds on an
Ubuntu runner and pushes SHA-tagged images to GHCR. It does not deploy. Verify package
visibility remains private and obtain pull access before using them on a server.
Use verified image digests for an actual release; base-image patch updates require
rebuilding and rerunning CI. PR CI builds images without publishing them.

For a later **authorized** release, configure production environment values, pull
images, take/verify backups before schema changes, then use the base Compose file
with `--profile edge`. This document is not authorization to deploy. Do not run the
CLI with development environment overrides against production data.

## Resource envelope

| Service | Memory cap | CPU quota |
| --- | --- | --- |
| PostgreSQL | 768 MiB | 1 CPU |
| Redis | 192 MiB (128 MiB data, noeviction) | 0.5 CPU |
| API, one process | 512 MiB | 1 CPU |
| Background worker, one worker | 512 MiB | 0.5 CPU |
| Next standalone server | 512 MiB (320 MiB V8 heap) | 1 CPU |
| Caddy | 128 MiB | 0.5 CPU |
| Migration, transient | 256 MiB | 0.5 CPU |

Steady container caps total 2,624 MiB, leaving roughly 1.4 GiB on the 4 GiB target
for Ubuntu, filesystem cache, Docker and transient work. CPU quotas are ceilings,
not reserved cores; services share the 2-vCPU host. No capacity/load-test claim is
made. Adjust only after measuring representative authenticated workloads.

PostgreSQL uses 192 MiB shared buffers, 4 MiB work_mem, and 30 connections. Redis AOF
uses every-second fsync and noeviction so queued work is not silently evicted. Redis
persistence is not a backup and can lose the latest second on failure. PostgreSQL,
Redis and Caddy volumes persist; application filesystems are read-only with bounded
tmpfs. Application images run as non-root, and Redis explicitly runs as its image user.

Docker JSON logs rotate at 10 MiB × 3 per service. The 80 GB disk has no automatic
quota enforcement: monitor volume/image/log growth and keep headroom (at least 20%).
Store encrypted backups off-host, set retention, test restores, and review image
cleanup manually. Do not run destructive prune/down-volume commands on production.
Rollback code with a previous verified image; data rollback requires a rehearsed
restore or forward fix. Do not assume Alembic downgrade is a safe production rollback.

## Sources consulted

- [FastAPI security](https://fastapi.tiangolo.com/tutorial/security/first-steps/)
- [Next.js installation](https://nextjs.org/docs/app/getting-started/installation)
- [RQ workers and JSON serialization](https://python-rq.org/docs/workers/)
- [Compose services and limits](https://docs.docker.com/reference/compose-file/services/)
- [Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)
- [pgvector container support](https://github.com/pgvector/pgvector)
