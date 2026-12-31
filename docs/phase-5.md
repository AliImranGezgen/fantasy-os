# Visual engine contract

Use runtime Task for explicit image jobs, Usage for reservations and Cache for
deterministic brief reuse. Ordinary ideas stop at ImageBrief. An immutable image
row binds the task, owner, evidence and file hashes. Separate visual decisions
avoid routing image approval through prose publication. Revalidate against the
owner vault on read and at decisions. Publish immutable files in Visuals/ beside
notes/ so the lore scanner cannot index generated prose. Use existing RQ only.

Authenticated /api/v1/images routes use existing CSRF. POST /brief accepts
{original,entity_ids,reference_ids,include_drafts,size,quality,format}
(1–5 entities, 0–2 approved references, sizes 1024x1024, 1536x1024, 1024x1536,
quality low/medium/high, format png/jpeg/webp). Returns
{description,sources:[{entity_id,name,path,status,revision,checksum,passage}],
required_traits:string[],unknown_details:string[],conflicts:string[],assumptions:string[],
estimate_micros,model,enabled,brief_hash}. POST /generate adds brief_hash and
request_key (UUID) to same input, returns {task_id,status}. Poll existing task
endpoint (adds image_id). POST /{id}/cancel uses task ID. POST /upload raw bytes
(max 6 MiB), repeated entity_ids query, Idempotency-Key UUID. GET collection
?offset=0&limit=12&approved=false&entity_id=optionalUUID returns {items,has_more}
(approved=true filters). GET /{id}, upload and POST /{id}/decision
{decision:approve|reject,proposal_hash} return image
{id,entity_ids,original,prompt,provider,model,sources,reference_ids,created_at,
checksum,width,height,format,cost_micros,status,proposal_hash,path,quality,size}
where status is draft/canon/stale/rejected and path is vault-relative Markdown.
GET /{id}/media?thumbnail=true or ?download=true.

## Operation and trust boundaries

The author resolves ambiguous names in the atlas by selecting stable IDs. The
ordinary Visual Agent can also look up a unique canon match. It has no generation
tool. Both paths rank literal passages, use visual vocabulary and separate
uncertainty markers and simple contradictory attributes. Review the evidence.
These heuristics can miss contradictions, particularly between documents.
The workshop takes up to four excerpts totalling 800 UTF-8 bytes per source,
caps the prompt at 12,000 bytes and keys cached analysis by owner, request,
source revisions, checksums, reference hashes and prompt version. It makes zero
text model calls. Existing text workflows continue to charge the shared ledger.
The model and rates bind the subsequent preview hash. The worker rechecks it
against the vault immediately before reserving.

The same workflow covers people, races, creatures, places, buildings, armies,
equipment, artifacts, landscapes, historical scenes, maps and concept art.
Maps are illustrations. Geography, text, likeness and cross-image consistency
require human verification. Draft passages require explicit opt-in. Images using
draft documents cannot be promoted. Approve the text separately and prepare a
new proposal against its new revision. An approved reference must share a subject
and its source history is carried forward (up to 12 inherited source IDs).

## External generation and accounting

The authenticated preview, uploads and review work with IMAGE_ENABLED=false.
For an explicitly authorized paid run set IMAGE_ENABLED=true on API and worker
and supply OPENAI_API_KEY to the worker alone. This switch is independent of
AI_ENABLED and STT_ENABLED. Use Compose's worker environment boundary. For native
processes keep secrets out of shared .env files. Only the generation request
sends the prompt and selected original reference bytes, including any embedded
metadata, to OpenAI. Remove unwanted metadata before uploading. There are no
live provider tests in the default suite.

Verified against OpenAI's [image guide](https://developers.openai.com/api/docs/guides/image-generation),
[Flare](https://developers.openai.com/api/docs/models/gpt-image-2.6-flare),
[Sunburst](https://developers.openai.com/api/docs/models/gpt-image-2.6-sunburst)
and [pricing](https://developers.openai.com/api/docs/pricing) on 2026-12-31.
IMAGE_MODEL accepts gpt-image-2.6-flare (default) or gpt-image-2.6-sunburst.
The adapter requests one raster, low complexity and explicit quality and size.
It uses /v1/images/generations for text and /v1/images/edits for prompt-based
editing with one or two selected images. Masks and interactive editing are out
of scope. The worker bounds the JSON response at 9 MiB and refuses remote URLs.

The defaults for IMAGE_TEXT_RATE, IMAGE_INPUT_RATE and IMAGE_OUTPUT_RATE are
5, 8 and 30 USD per million tokens respectively. Recheck standard rates before
enabling. The displayed reservation uses prompt byte length plus 1,024 tokens,
8,192 input tokens per reference and 16,384 output tokens. These are local
safety margins across the allowed settings, independent of quality discounts.
They are not contractual provider maxima. Actual token splits replace estimates
when complete. Cost uses configured rates without cache discounts and may differ
from invoices. Missing usage or ambiguous errors retain the reservation. Check
/api/v1/usage and the provider billing console before requesting another image.
Each new paid request needs a fresh UUID. Reuse the same key for transport retries.

IMAGE_TASK_BUDGET_USD defaults to 1 and IMAGE_DAILY_LIMIT to 10 reservations.
All charge paths serialize on the owner row for AI_DAILY_BUDGET_USD and
AI_MONTHLY_BUDGET_USD (UTC). One existing RQ worker handles one job at a time.
IMAGE_TIMEOUT_SECONDS defaults to 150 (10–240) with a hard RQ deadline 60 seconds
later. Queued jobs can be cancelled. There is no automatic retry or in-flight
refund. The committed generating state prevents repeat charges after interruption.
Resume via the task page to check interrupted work. Before durable staging,
lost output may require a new explicit generation. Failed or uncertain requests
never resume a paid call.

## Vault and recovery

Back up PostgreSQL and the whole private owner directory together, including
.fantasy. Use the owner directory as the Obsidian vault named by user ID for deep
links. Notes in Visuals/ record the initial draft, embed the immutable sibling
attachment and link safe paths under notes/. Ambiguous filenames keep provenance
IDs only. SQL stores the full original, prompt and durable decision. A decision
hash covers the complete immutable record including file checksum and direct
and inherited source versions. Source availability, path, lifecycle, revision
and live bytes are checked on read. Changed sources show as stale and disappear
from approved selection. No canon note changes. Preserve the original for audit
and make a fresh draft for review against revised evidence.

A pending SQL record precedes hidden staging. The owner lock, descriptor-relative
no-follow opens, checksums, hard links and fsync protect publication. The note
is published last. Resume interrupted publishing via the existing task endpoint,
or replay an upload with the same UUID, subjects and bytes. Recovery verifies
prior destinations, repairs complete staged writes and clears transaction scratch
files. On conflict retain the journal, original and destination, inspect hashes
and restore from an authorized backup before resuming. Never overwrite by name.
Downgrading 0005_visual removes visual metadata and decisions. Test rollback on
a disposable copy and retain the database backup for restoration.

The owner storage limit IMAGE_STORAGE_BYTES defaults to 2 GiB, counting originals,
thumbnails and 16 KiB overhead per record including unfinished publications.
IMAGE_MIN_FREE_BYTES leaves 1 GiB by default. Gallery responses expose used,
limit and filesystem free bytes for monitoring. No automatic original deletion.
The API admits two simultaneous uploads and one decoder, with single-frame PNG,
JPEG and WebP up to 6 MiB, 4,096 per axis and 4,194,304 pixels. Compressed PNG
text and color profiles are restricted. Derived JPEG thumbnails fit within
320 pixels. Authenticated media is private and uncached. No image bytes enter
Redis, workflow checkpoints, SQL or application logs. No permanent services or
memory limits changed. Load-test private fixtures before raising any limits.
