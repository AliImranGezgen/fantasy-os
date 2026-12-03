# Codex development agents

The primary session is lead architect and integrator. These six roles are coding
collaborators. They are **not** the six future Fantasy OS runtime agents; those
runtime responsibilities have not been specified or implemented.

## Configuration

Each `.codex/agents/<name>.toml` uses the current
[standalone custom-agent schema](https://learn.chatgpt.com/docs/agent-configuration/subagents):
`name`, `description`, and `developer_instructions`, all strings. Model, reasoning,
provider, permissions, and MCP settings are deliberately not overridden. No
`.codex/config.toml`, global configuration changes, legacy `[agents.<role>]`
registrations, or feature-flag changes are required for this setup.

Current documentation says subagents are enabled by default. Local CLI 0.172.0
reports deprecated `multi_agent=true` and `multi_agent_v2=false`; this setup does
not toggle them. Available tools and managed policies in the active client remain
authoritative. This session's collaboration API accepts task instructions but has
no custom-agent role selector, so the named-role invocation path was not exercised
here. Native skill discovery and session initialization were verified separately.

## Ownership

| Role | Independent work | Boundaries |
| --- | --- | --- |
| `backend-engineer` | FastAPI, persistence, API behavior, retrieval enforcement | Lead coordinates shared contracts and migrations |
| `frontend-engineer` | Mobile PWA, Turkish UI, accessibility, offline/privacy behavior | No unilateral backend or dependency changes |
| `lore-systems-engineer` | Lore semantics, vault integration, runtime graphs and provenance | No invented canon or runtime agent roster |
| `security-engineer` | Evidence-based security review and assigned remediations | Read-only by default; no production probing |
| `qa-engineer` | Test design, integration/browser validation, release evidence | No product edits merely to make tests pass |
| `devops-engineer` | CI, packaging, backups, operations and VPS capacity | No implied deployment or destructive migration authorization |

These are logical ownership areas, not existing application directories. The lead
assigns actual file paths when a task starts. Every delegation includes the goal,
readable context, writable paths, acceptance criteria, and expected return format.
Agents report scope conflicts before editing. Shared manifests, schemas, lockfiles,
and migrations have one writer at a time. Reviews can run concurrently with edits
only if tied to an identified revision; recheck relevant findings after changes.

Prefer one specialist at a time for dependent work. Parallelize only independent
tasks within the client's available concurrency and the task's authorization.
The current session exposes four total slots; that is not a permanent project
setting and does not require all six agents to run together. No agents were spawned
to implement application code during setup.

## Invocation

Start a fresh Codex session from the repository so it discovers the new files:

```sh
cd /path/to/fantasy-os
codex
```

Ask the lead to delegate by the configured name, for example:

> Use the security-engineer custom agent to review AGENTS.md and docs/ for unsafe
> development guidance. Read-only; return findings with evidence. Do not implement
> application code or contact external services.

For a later implementation task:

> Delegate the agreed API validation task to backend-engineer. Allow writes only
> to the exact module and test paths listed in this task; report any contract
> changes to the lead before editing.

These are natural-language delegation requests, not invented `/backend-engineer`
commands or `codex --agent` flags. Skills are separate and can be invoked explicitly,
for example `$obsidian-vault`, `$security-review`, or `$release-validation`.

If the active client does not expose named custom-agent selection, report that
limitation. The lead can read the requested role file and perform the scoped work,
or pass its instructions through an available delegation tool when authorized;
do not claim this proves native role loading. Do not weaken sandbox or managed
policy to enable delegation. Check current documentation and client capabilities
before changing settings.
