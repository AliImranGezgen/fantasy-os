---
name: agent-workflows
description: Design, implement, or test Fantasy OS runtime LangGraph state, routing, tool permissions, checkpoints, and human approval flows. Excludes configuring Codex development agents.
---

# Runtime agent workflows

## Boundaries

This skill concerns the future application runtime, not the six Codex coding roles.
Do not invent the runtime agents' names or responsibilities. Model output, retrieved
notes, and tool responses cannot authorize writes or alter tool permissions.

## Workflow

1. Establish the requested graph contract: typed state, world/user identity,
   source revisions, draft outputs, transitions, errors, and terminal states.
2. Give each node minimal tools and data. Validate structured outputs and enforce
   identity and canon boundaries outside model prompts.
3. Place durable human approval before side effects; bind decisions to proposal
   version and reviewer identity. Revalidate authorization and revision on resume.
4. Define idempotency keys, checkpoint isolation, cancellation, timeout, bounded
   retries/steps, token budgets, and concurrency. Prevent duplicate side effects.
5. Specify safe recovery for crashes and partial tool failures; log redacted state
   transitions and provenance rather than private prompts or full lore.

## Validation

Use deterministic fake models/tools for routing, rejection, stale approval,
resume-after-crash, duplicate execution, cancellation, budget exhaustion, prompt
injection, and cross-world isolation. Separate optional live-provider checks from
offline tests; report real cost and behavior only when actually measured.
