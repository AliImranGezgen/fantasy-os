---
name: release-validation
description: Validate a Fantasy OS change or release candidate using repository checks, lore invariants, browser flows, and operational evidence. Use before handoff or an authorized release; does not itself authorize publication.
---

# Release validation

## Boundaries

Validate the actual candidate revision. Do not invent commands, passing checks,
screenshots, benchmarks, or security guarantees. Do not deploy, push, merge, or
publish merely because checks pass. Setup-only changes need setup checks, not
application scaffolding or fake application tests.

## Workflow

1. Inspect the diff and existing test commands; select checks matching changed
   behavior. Record environment, revision, prerequisites, and known limitations.
2. Run applicable formatting, lint, types, unit, integration, migration, and build
   checks. Keep provider-backed tests optional and separate from deterministic CI.
3. Verify canon/draft separation, approval races, vault preservation, authorization,
   retrieval isolation, and bounded failures where the change touches them.
4. For UI changes, exercise the target flow on mobile and desktop, including Turkish
   labels, keyboard/focus, loading/errors, offline behavior, and private cache cleanup.
   Use available browser tooling; inspect screenshots before claiming visual results.
5. For deployment changes, check resource limits, backups, migration and rollback
   evidence. Review tracked files for secrets, private data, and accidental artifacts.
6. Report pass/fail/blocked/not-run separately with commands and evidence. Keep
   unresolved release blockers explicit and hand them to the responsible owner.

## Validation

Rerun affected checks after fixes. A build is not a browser test, mocked providers
are not live integration proof, and configuration parsing is not deployment proof.
Release readiness requires evidence for each applicable acceptance criterion.
