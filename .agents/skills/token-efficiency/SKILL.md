---
name: token-efficiency
description: Keep Fantasy OS development work and future runtime AI designs within justified context, token, and cost budgets. Use when planning or executing multi-step development, delegation, retrieval, or model-call changes.
---

# Token efficiency

## Boundaries

Efficiency must preserve correctness, lore evidence, authorization, and release
coverage. Follow existing project rules; do not use budget pressure to omit required
checks or claim unfinished work is complete. This skill authorizes no new features.

## Development workflow

1. Reuse existing code, decisions, and documentation. Resolve only new architectural
   questions; avoid speculative features, dependencies, or refactoring.
2. Locate relevant files with targeted searches, then read only needed sections.
   Load the minimum context and applicable skill references. Reuse prior findings;
   reread unchanged files only when lost context or a specific uncertainty requires it.
3. Use one primary agent by default. Spawn a specialist only for a justified,
   bounded task whose independence or expertise outweighs coordination/context cost.
   Give concise instructions, exact paths, acceptance criteria, and a short report
   contract. Do not duplicate investigations or spawn agents merely to stay busy.
4. Make the minimum tool calls needed to establish evidence. Batch independent
   checks, limit output, and avoid repeated polling or checks without new evidence.
5. During development, run targeted tests for affected behavior and dependencies.
   At release gates, run the comprehensive applicable suite, integration/security
   checks, and required browser/operational checks. Use release-validation to report
   failures, blockers, and unrun checks; do not shrink release coverage to save tokens.

## Future runtime AI design

- Prefer deterministic parsing, validation, lookup, and rules before model calls.
  Execute agents conditionally; do not run the entire graph for every request.
- Use hybrid lexical/structured and semantic retrieval, filtering world, access,
  and canon status before selection. Limit source count and context tokens while
  retaining provenance; disclose insufficient evidence instead of inventing facts.
- Cache by task, authorized scope, source revisions, prompt/config version, and
  model identity. Invalidate on relevant changes; never reuse stale approvals or
  leak results across users, worlds, or canon/draft boundaries.
- Route models by task complexity and measured quality. Escalate only when needed;
  bound output, retries, and graph steps. Deduplicate equivalent in-flight requests
  and reuse valid results instead of making unnecessary repeated AI calls.
- Account for input, output, cached tokens, calls, and cost per task/provider;
  distinguish estimates from actual usage without logging private source text.
  Enforce configurable task/user/period spending limits before calls, reserve for
  concurrent work, and reconcile actual cost. Stop or defer with an explicit status
  when a limit is reached; never silently raise it.

## Validation

For development, confirm reads, delegation, and repeated checks were necessary and
the task's required evidence remains complete. For runtime changes, test conditional
routing, retrieval limits, cache invalidation/isolation, deduplication, accounting,
and concurrent budget exhaustion with deterministic fakes. Measure savings against
a baseline before claiming them; implement runtime mechanisms only when requested.
