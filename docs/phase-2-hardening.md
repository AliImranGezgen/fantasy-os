# Phase 2 final review and vault hardening

Scope: PR #2, following `eaed488`. No new service, dependency or migration;
existing one-API/one-worker CPU and memory limits remain unchanged. Tests use
isolated synthetic notes, never an author's vault.

## Indexed paths and recovery (P1)

[Review finding](https://github.com/AliImranGezgen/fantasy-os/pull/2#discussion_r4816190624).
An indexed path remains reserved for its entity even when an external edit removes
its file or a rebuild marks it unavailable. The writer checks owner-scoped indexed
path ownership, including Turkish/Unicode-normalized collisions, before creating a
journal or publishing any bytes. The same check protects indexing and recovery.
A missing file is not authorization to reassign its stable identity.

Legacy pending journals can contain files already published by the old behavior.
Recovery rolls back failed indexing transactions on permanent domain or constraint
conflicts, archives available conflict bytes, and marks the journal `conflict` with
an error code. It does not overwrite or delete the target, held original, staged
proposal or journal. Later recovery passes skip terminal journals and unrelated
writes continue. Operational database failures still propagate with the journal
pending, preserving retry after infrastructure recovers.

Manual recovery: pause external synchronization, back up the owner vault including
`.fantasy`, inspect the conflict API/download and journal's target/transaction ID,
and compare the held `.old`, proposed `.new` and immutable history snapshots.
The indexed UUID remains authoritative for identity. Do not delete a journal merely
to suppress an error or reuse a completed request key. Apply an explicitly reviewed
source correction and rebuild; use a new request key for a new authorized action.
This phase adds no automatic conflict resolution or destructive repair command.

## Prospective file counts (P2)

[Review finding](https://github.com/AliImranGezgen/fantasy-os/pull/2#discussion_r4816190633).
Creation checks `current Markdown count + 1` against `vault_max_files` before journal
creation/publication. Updates and renames do not add a document. Rejection leaves
files, identity rows and request journals unchanged. Capacity regressions use 1, 2
and the configured default (1,000), including updates and nested renames at capacity.
The independent traversal-entry bound has a floor of 64 entries, so a small file
limit does not prohibit ordinary nested paths; depth and scan-byte limits still apply.
Noncooperating external writers can exceed these limits outside the application.

## Publication consistency decision

Retain no-clobber publication rather than introducing an unsafe overwrite:

| Strategy | Assessment |
| --- | --- |
| Atomic replacement (`rename`/`os.replace`) | Keeps the destination continuously present, but unconditionally replaces an existing target. A hash/stat check beforehand cannot prevent an external replacement between check and syscall. |
| Linux `RENAME_NOREPLACE` | Rejects an existing destination; it does not atomically update an existing note while comparing its revision. Moving that note first still creates a gap. |
| Linux `RENAME_EXCHANGE` | Swaps two paths atomically and retains both inodes, but does not condition the swap on the expected target revision. Validating afterward and swapping back can race another editor. It also needs a different macOS implementation. |
| Existing retained-inode plus no-clobber link | Preserves the original and refuses a competing new destination. Retained because it honors preservation without a new storage contract; it still has an absent-path interval. |

These syscall properties are documented in [rename(2)](https://man7.org/linux/man-pages/man2/rename.2.html).
Filesystem locks are advisory; shared locks coordinate participating readers with
an exclusive writer, not arbitrary editors. See [flock(2)](https://man7.org/linux/man-pages/man2/flock.2.html).

Entity detail/export reads now hold a shared writer lock while refreshing indexed
metadata and reading bytes. They see a complete app write or receive the bounded
busy error; they do not see the normal in-progress path gap. A missing file after a
crash is an explicit `document_unavailable` conflict, not a fabricated empty note.
An indexed UUID is not used to serve another valid entity's bytes at a reused path.

Residual boundaries: Obsidian/Syncthing and other filesystem readers do not take
this lock and can still observe the gap. A crash can leave it until recovery runs.
External in-place writes through an already-open descriptor can occur after the
last checksum check; the held inode retains those bytes, but late edits are not
necessarily detected automatically. History and journals must not be pruned while
editors or synchronization may still reference them. Preview scans remain optimistic
snapshots; import/rebuild recheck their checksums rather than promise filesystem-wide
atomicity. No uninterrupted atomic-replacement guarantee is claimed.

## Validation

The new regression module reproduces P1 on indexed and unavailable records, exercises
a legacy permanently conflicting journal twice, and verifies unrelated writes/rebuild
remain possible while conflict evidence and identity survive. It covers prospective
limits, rollback-free rejection, reader/writer coordination, crashes in the absent
interval with and without a competing replacement, and edits through an old open
file descriptor. Existing database-failure and external-race tests remain in place.
These are controlled failure injections, not a machine power-loss test.

Local results and the final CI run are reported on [PR #2](https://github.com/AliImranGezgen/fantasy-os/pull/2).
CI includes the complete backend suite, real PostgreSQL/pgvector migration round trip
and drift checks, Redis/RQ indexing, frontend browser regression, private bind mounts,
owner isolation and container-recreation persistence. No production deployment or
VPS capacity benchmark is performed by this review.

Local validation on 2026-12-10: 10 targeted hardening cases passed; complete backend
suite 58 passed / 2 explicit infrastructure skips; Ruff, formatting and mypy passed.
Frontend lint/type checks and all 6 desktop/mobile browser regressions passed.
Docker/pgvector execution remains the Ubuntu CI boundary on this Mac. The existing
Starlette TestClient deprecation warning remains non-failing.
