# Phase 2: deterministic Obsidian lore engine

## Storage contract

Markdown is authoritative. PostgreSQL contains owner-scoped metadata, relationships,
revision/audit state and rebuildable retrieval indexes. No runtime AI agents or
provider calls are part of this phase. Existing session authentication, CSRF,
SQLAlchemy, Alembic and Redis/RQ remain the integration boundaries.

The API and existing worker share `VAULT_ROOT=/vault` in containers. Set
`VAULT_HOST_PATH` to an existing absolute host directory. Compose refuses to create
that directory implicitly. Only the API and worker mount it; neither Caddy nor the
frontend can serve its files. Each authenticated user's files are isolated beneath
a server-derived owner directory. Do not point development or tests at a real vault.

For an explicitly provisioned Ubuntu host, prepare a new dedicated directory:

```sh
sudo install -d -m 0700 -o 10001 -g 10001 /srv/fantasy-os/vault
# Set VAULT_HOST_PATH=/srv/fantasy-os/vault in the private Compose .env.
```

This command is documentation, not a performed production deployment. Do not
recursively change ownership or permissions of an existing author vault. Import
from a deliberately selected copy after reviewing the preview instead.

For native development, create a private temporary directory owned by the current
user and configure `VAULT_ROOT` in the backend environment. Never use production
credentials or lore in tests. Container development also requires a prepared bind
source writable by UID 10001 (Docker Desktop ownership semantics may differ from
native Linux).

## Durability and concurrency boundaries

All application mutations go through one writer. Future agents must call that
service rather than write paths directly. Caller revision/checksum preconditions,
per-owner locks, immutable history and recovery journals protect against stale
application writes and preserve conflicting content. An external editor does not
participate in application locks; synchronization must be paused for maintenance
or recovery. Filesystem operations and a PostgreSQL commit are not one distributed
transaction, so recovery state is explicit rather than treated as a successful edit.

Deletion and merging remain proposals. A rename must preserve entity identity and
must not silently rewrite other prose or resolve ambiguous wikilinks. Retrieval
must filter owner and lifecycle status before selecting results, with canon as the
default. Missing references remain unresolved; the system cannot invent lore.

## Operations and resource budget

No permanent service is added. Keep the Phase 1 single API process and single RQ
worker, existing CPU/memory limits, PostgreSQL configuration and Redis queue bounds.
Production images still build outside the VPS. Vault files, revision history and
conflict evidence consume host disk in addition to PostgreSQL and Docker images;
monitor free space on the 80 GB host and reject work safely when storage is full.
Do not silently prune author history to recover space.

Back up the private vault, including internal history/journals, together with
PostgreSQL application state. A search-index rebuild is not a substitute for
revision/audit backups. Stop mutations and external synchronization for a consistent
backup, and rehearse restoration on an isolated host before relying on it. Syncthing
installation, production backup automation and VPS deployment are outside this phase.

## Documents, imports and API

A note has UTF-8 YAML frontmatter with `id` (UUID), `type`, `name`, `status`,
`revision` (UUID), `created_at` and `updated_at` (ISO timestamps). Optional `aliases`,
`sources` and typed `relations` are lists. Custom entity types are accepted. The
checksum is computed over complete original bytes and returned by the API, not
embedded into its own document. Unknown YAML fields and unchanged body text are
preserved. YAML aliases/anchors, duplicate keys and executable tags are rejected.
The parser preserves original bytes for export; modified known metadata fields
are minimally re-emitted, so comments within those changed fields can change.

Use the existing `/api/auth/login` cookie and CSRF token. Every modifying request,
including preview requests, requires the configured `Origin` and `X-CSRF-Token`.
All routes below are under `/api/v1` and are owner-scoped:

| Route | Behavior |
| --- | --- |
| `GET /entity-types`, `POST /templates` | Supported types and a draft metadata template with an empty body |
| `POST /entities` | Create from `markdown`, optional relative `path`, and `idempotency_key` |
| `GET /entities`, `GET /search` | `q`, `status` (default canon), `mode`, `offset`, `limit` |
| `GET /entities/{id}`, `GET /entities/{id}/export` | Metadata/current Markdown or original bytes as a download |
| `PUT /entities/{id}` | Replace explicitly supplied Markdown with revision/checksum guards |
| `POST /entities/{id}/rename` | Change path while preserving UUID and body |
| `POST /entities/{id}/relations` | Add an explicit typed relation through the writer |
| `GET /entities/{id}/relations` | One-hop traversal; `backlinks=true` reverses direction; status-filtered and paginated |
| `GET /entities/{id}/revisions`, `POST /entities/{id}/restore` | History and guarded restoration creating a new revision |
| `POST /imports/preview`, `POST /imports` | Read-only scan and fingerprint-bound approval to index |
| `POST /index/rebuild`, `GET /index/status` | Queue a bounded scan on the existing RQ worker; inspect resulting state |
| `GET /duplicates` | Candidate names/aliases for human review, never automatic merging |
| `GET /conflicts`, `GET /conflicts/{id}`, `GET /conflicts/{id}/export` | Conflict metadata, readable evidence and exact preserved bytes |
| `POST /entities/{id}/proposals`, `GET /proposals` | Store revision-bound delete/merge proposals; execution is disabled |

Update, rename, link and restore requests require `expected_revision`,
`expected_checksum` and `idempotency_key`. Restore additionally takes `revision_id`.
Reusing a writer key with different input is rejected; retrying identical input
returns the recorded result. Creating canon or promoting a draft requires
`approve_canon: true`; promotion also checks the current revision and checksum.
IDs are globally unique: importing the same UUID under a different owner is a
conflict rather than authorization to that owner's data.

To import an existing vault, retain the original and place an explicitly selected
copy of its Markdown tree under `<VAULT_ROOT>/<authenticated-user-id>/notes`.
Never copy over existing application notes; start with an empty owner vault or
review collisions first. Preview returns checksums, a fingerprint, missing metadata,
duplicate identities/names and normalized filename collisions. Commit with
`{"fingerprint":"<preview fingerprint>","approved":true}`. It indexes valid notes
without rewriting source files; invalid/conflicting notes remain unchanged and
are reported for review. Metadata corrections are explicit author edits or guarded
writer requests, never invented fantasy content. Do not sync the private `.fantasy`
application history/journal directory through Obsidian or Syncthing.

External editing is detected by checksum comparison during guarded writes and
explicit scans. There is no continuous watcher or installed Syncthing service.
After external changes, enqueue a rebuild; changed notes are reindexed, missing
or duplicate identities are marked unavailable with conflict evidence, and stale
embedding metadata is invalidated. Interrupted scans do not finalize a partial
snapshot. Attachments are referenced, not uploaded, fetched or executed. Wikilink
headings/block fragments are retained; ambiguous references remain unresolved.

## Search and semantic extension

Exact UUID/name/alias matching and PostgreSQL `simple` lexical search use Unicode
NFC and Turkish-aware dotted/dotless-I normalization without English stemming.
A GIN expression index supports lexical lookup. Responses carry source path,
revision and checksum; relationship responses add Markdown-body line number and link fragment.

`app.lore.semantic.Embedder` is an opt-in adapter contract for 384-dimensional
vectors. `refresh_embedding` validates the source hash, reuses unchanged
hash/model results, and sends at most the name plus 2,000 body characters to an
explicitly supplied adapter. `semantic_ids` filters owner, lifecycle status,
model and current source checksum before vector ranking. No provider SDK or
credentials are configured. Public `mode=semantic` therefore explicitly reports
lexical fallback and `semantic_available=false`; provider wiring is future work.
Acceptance tests use deterministic fake vectors against real pgvector.

Migration `0002_lore` follows `0001_auth`: entities, aliases, relations, sources,
revisions, audit, conflicts, index state and proposals, plus vector storage and the
lexical GIN index. It requires the existing pgvector bootstrap. Downgrading drops
these Phase 2 database tables and must only be tested on disposable databases;
it does not delete Markdown, but loses application metadata/history references.

## Explicit limits

Defaults are 512 KiB per document, 1,000 Markdown files and 32 MiB per scan;
configured upper bounds are 10,000 files and 128 MiB. Directory depth and total
entries are also bounded. Writer lock acquisition stops after three seconds.
Search and relationship pages return at most 100 items. Bodies and vectors are
not loaded for ordinary metadata lookup. These are safety limits, not measured
VPS throughput guarantees.

File publication never exposes partially written bytes. To avoid replacing an
external editor's competing inode, updates first retain the old inode and then
publish without clobbering. This creates a short missing-path interval; it is not
an uninterrupted atomic replacement. Recovery on the next writer/rebuild operation
reconciles pending journals and preserves competing versions. Noncooperating
editors can still modify an already-open inode, so pause external synchronization
for maintenance. History and journals are retained without automatic deletion;
monitor disk use. Production backup/restore and simultaneous Syncthing behavior
have not been validated.

The [final hardening review](phase-2-hardening.md) documents indexed-path reservation,
prospective file limits, API reader locking, terminal recovery conflicts and the
remaining external-editor publication limitations.
