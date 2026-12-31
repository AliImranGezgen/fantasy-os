# Phase 4 mobile atlas

## Decisions and ownership

The Next.js interface extends the existing FastAPI authentication, deterministic
lore APIs and durable runtime workflows. It does not replace the Phase 1–3
contracts. Turkish copy, an immediately accessible idea composer and a readable
encyclopedia take priority over decorative fantasy imagery.

The visual system uses graphite `#171a1b`, slate `#22282a`, parchment `#eee4cf`,
limestone `#b3b3a6`, antique gold `#c7aa6f` and sage `#92b8a1`. Serif titles and
system sans body text form an atlas layout with a desktop navigation rail and
a horizontally scrollable mobile navigation bar. Canon and draft labels communicate status in text as
well as color. No franchise artwork or decorative-image dependency is introduced.

The frontend owns presentation, local capture and explicit user actions. The
server remains authoritative for permissions, costs, lore revisions and approval.
Revising an AI proposal creates a fresh submission. It cannot reuse an old approval
hash or turn a rejected/stale proposal into an authorized mutation.

## Offline and device storage

Unsent ideas use owner-scoped IndexedDB records and stable idempotency keys. Active
application retries must verify the authenticated owner before transmission.
Logout removes authenticated in-memory views but does not delete unsent work.
Authentication failures stop automatic transmission until the same author signs
in again. Editing a queued payload requires a new request identity.

Private API responses and lore pages must not enter a public service-worker cache.
The offline capture surface is separate from server-authoritative lore and approval
data. No guaranteed synchronization is promised while the application is closed.

Browser storage is not a backup. Device users, same-origin scripts, extensions,
browser eviction and manual site-data clearing remain relevant limitations. A
nonextractable browser encryption key does not provide hardware-backed protection
or protection from compromised same-origin JavaScript. Export or submit valuable
drafts when connectivity permits; do not describe browser persistence as guaranteed.

## Speech contract

Recording and transcription are explicit actions, followed by transcript review
before idea submission. The browser records a supported native format, then
decodes/resamples to PCM16 mono 16 kHz WAV. Server validation enforces 90 seconds
and 3,000,000 bytes independently of client metadata. Unsupported recording or
decoding must leave text capture available and report a Turkish error.

The authenticated upload creates a durable transcription job. The existing RQ worker executes
the configurable external provider adapter; only the worker receives its API key.
Temporary audio is private database data, with bounded retention and capacity,
not an Obsidian note or publicly served attachment. Cancellation cannot guarantee
that an already-started provider call was unbilled. Transcript completion never
automatically submits an idea or changes lore.

`STT_ENABLED=false` is the default. Enabling it requires an explicitly selected
supported model and verified `STT_USD_PER_MINUTE`; the default zero price does not
authorize free calls. Speech and text processing share owner day/month spending
limits. Display calculated cost estimates separately from provider invoices and
provider-enforced account limits. CI uses mocks and makes no live paid calls.

## Timeline and graph

Chronology comes only from authored structured frontmatter. Optional labels,
calendar and sort order are backward-compatible metadata; absent or relative dates
remain explicit. File timestamps are not fictional historical dates. Reindexing
derives metadata without silently changing Markdown prose.

The graph uses existing relations, bounded retrieval and deterministic client
layout. Pan/zoom and selection have keyboard/list alternatives. It does not infer
relationships or invoke a model. Lifecycle filters must preserve canon/draft
distinctions rather than presenting all notes as canon.

## Operations and browser limitations

No permanent service, local speech model or new public port is required. One API
worker and one RQ worker retain their existing memory limits. Production images
are built outside the 2 vCPU / 4 GB VPS. Temporary audio, checkpoint/history and
database growth require monitoring within the 80 GB disk budget.

Microphone permission, recording/decoding formats, installation prompts and
storage eviction vary by browser. Real iOS/Android device installation, audio
permissions and live-provider quality require separate manual validation; desktop
browser emulation is not evidence that those device behaviors work.

References: [recording format detection](https://developer.mozilla.org/en-US/docs/Web/API/MediaRecorder/isTypeSupported_static),
[browser storage and eviction](https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria).

## Upgrade and verification

Apply Alembic revision `0004_mobile` before starting the updated API and worker.
Back up PostgreSQL before a downgrade, which removes speech jobs, speech usage
and chronology index columns. Rebuild the index after upgrading to include
existing authored `chronology` objects. String fields are `calendar`, `label`,
`start_label` and `end_label`. The optional integer `sort_order` specifies
author-defined placement. Leave unavailable fields absent.

For offline use, open the dashboard online first and let the service worker
install. Reloading that tab offline uses a session-scoped owner identifier.
A fresh session requires sign-in to rediscover earlier drafts. The service
worker caches the public dashboard shell and static assets. It never caches
API responses. The active application checks up to ten pending ideas per pass
and reuses each request key after a lost response. Avoid editing one draft in
multiple tabs. Wait for the saved indicator before closing the tab.

The microphone policy permits same-origin capture. HTTPS or a trusted
loopback context is required. Only the transcription route accepts up to
3,000,000 bytes at Caddy. Audio expires after 24 hours with cleanup on access
and worker maintenance. Transcription does not delete the device copy.
Use the device deletion control when finished. A disconnected request may
have incurred a charge. Retry using the existing job after checking its status.

Run `npm run lint`, `npm run typecheck`, `npm run build` and `npm test` in
`frontend` with Playwright Chromium installed. The mock suite uses synthetic
records and generated microphone samples. Container CI additionally exercises
real auth, task submission, the disabled speech provider and persistence.
