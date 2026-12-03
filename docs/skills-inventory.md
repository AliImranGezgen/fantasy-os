# Skills inventory and review

Reviewed on 2026-12-03. Only one external skill was installed; all changes are
repository-scoped. No global skill or user configuration was overwritten.

## Installed repository skills

| Skill | Origin | Use |
| --- | --- | --- |
| `obsidian-vault` | Custom | Safe Markdown, metadata, links, synchronization and recovery |
| `lore-integrity` | Custom | Evidence, chronology, canon/draft separation and retrieval |
| `agent-workflows` | Custom | Runtime LangGraph contracts, limits, checkpoints and approvals |
| `visual-lore` | Custom | Lore-grounded image proposals and provenance |
| `security-review` | Custom | Scoped trust-boundary review and evidence-based findings |
| `vps-deployment` | Custom | Resource budgets, authorized deployment, backups and rollback |
| `release-validation` | Custom | Reproducible checks and honest release evidence |
| `token-efficiency` | Custom | Targeted development context, justified delegation, and future runtime token/cost controls |
| `frontend-design` | Anthropic, Apache-2.0 | Intentional UI design, typography and accessible responsive layouts |

Each custom skill has explicit triggers, boundaries, workflow, and validation.
Custom skills contain instructions only: no executables, hooks, network installers,
or extra dependencies. `agent-workflows` concerns the application runtime, while
`.codex/agents` concerns development collaborators.

New skills are available to discovery on the next turn; start a fresh session if
the current client caches its catalog. Explicit invocation uses `$skill-name`.
Native Codex discovery found all nine skills enabled with no errors after environment
finalization. All nine passed the bundled skill validator; existing skills were unchanged.

## External installation recommendation and outcome

Install **only `frontend-design` now**. Its complete folder was inspected before
installation: `SKILL.md` and `LICENSE.txt`, no scripts, binaries, hooks, or package
dependencies. It provides useful design guidance without selecting an application
framework or installing infrastructure. Its creative copy guidance must not be
used to invent canon; project rules require Turkish interface copy and preservation
of the user's lore. External assets/fonts would require their own license/privacy
review when chosen. The skill itself performs no automatic external actions.

Installed unmodified with the bundled skill installer, pinned to
[`anthropics/skills@6e83444`](https://github.com/anthropics/skills/tree/6e83444ffacecd38b93d1be8381967de84a427f6/skills/frontend-design).
The Apache-2.0 license is retained in the installed directory. SHA-256:

```text
SKILL.md    d91970639e9f5c37682ac7ab60094d35f1c7c1f38d731bd56396563aee10c1d3
LICENSE.txt 0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594
```

Updates are manual: inspect the new pinned revision, dependencies, scripts,
instructions, license and permissions; compare changes before replacing files.
The install helper was inspected too: it downloads/extracts into a temporary
directory, checks selected paths, refuses an existing destination, and copies the
selected folder. Download mode was used; no candidate script was executed.

## Catalog review and deferred candidates

The [OpenAI skills README](https://github.com/openai/skills/blob/49f948faa9258a0c61caceaf225e179651397431/README.md)
explicitly marks that repository deprecated and directs users to
[OpenAI Plugins](https://github.com/openai/plugins). The bundled installer still
defaults to the old catalog, so its default is not evidence of current maintenance.

Reviewed catalog revisions:

| Repository | Revision |
| --- | --- |
| `openai/plugins` | `981b02c0c44058b595f3b4180002c3ae3c806d40` |
| `openai/skills` | `49f948faa9258a0c61caceaf225e179651397431` |
| `anthropics/skills` | `6e83444ffacecd38b93d1be8381967de84a427f6` |

| Candidate | Inspected material and implications | Decision |
| --- | --- | --- |
| OpenAI `build-web-apps` | Plugin manifest declares MIT; read frontend-app-builder and frontend-testing-debugging instructions. Builder mandates extensive image concepting; bundle also includes Stripe/Supabase guidance. Testing skill expects a Browser skill/runtime not listed in this session, then Playwright fallback. | Defer entire bundle; not a minimal fit for this private PWA/FastAPI project. Supporting bundle files were not fully audited and are not approved for installation. |
| OpenAI GitHub plugin | MIT declared in manifest; connector/CLI workflow, app and MCP configuration. GitHub tools and `gh` already available. | Reuse existing capabilities; no duplicate installation. Repository authorization remains untested. |
| Legacy `gh-fix-ci` | Read SKILL.md and Apache-2.0 license header; requires authenticated `gh`, includes a Python log-inspection helper and approval-driven workflow. | Defer: deprecated catalog, no remote/CI exists. Helper not fully audited, so not approved to run/install. |
| Legacy `playwright` | Read SKILL.md, wrapper source; wrapper runs unpinned `npx --yes --package @playwright/cli`, assumes a global skill path, and defaults to exploratory CLI automation. | Defer: deprecated source and implicit package execution. Prefer future pinned project-local test dependencies. |
| Anthropic `webapp-testing` | Read SKILL.md, Apache-2.0 license header, and complete with_server.py. Requires Python Playwright/Chromium. Helper uses shell=True on supplied commands, pipes output without draining, and terminates shell processes rather than complete process groups. Instructions favor networkidle, problematic for persistent connections. | Defer; no app exists, dependencies absent, lifecycle and waiting behavior need adaptation/review. No helper executed. |
| Legacy `security-best-practices` and `security-threat-model` | Read both entrypoints; best-practices license header is Apache-2.0. They use framework-specific references and contain review/approval workflow assumptions. References were not fully audited. | Do not install; use the focused custom security-review skill and current framework sources during implementation. |
| Planning/implementation management | Built-in planning, root guidance, explicit ownership, and release-validation cover current needs; no external task service required. | No additional skill or MCP installed. |

Rejected/deferred packages are **not** represented as fully audited. Only the
installed package received a complete folder and license review. No broad plugin
bundle, third-party executable, automatic update hook, or deployment integration
was installed. The instruction review is a scoped risk assessment, not a security
certification of the upstream repositories.

## Existing skills and capabilities

The local system skill directory contained `openai-docs`, `skill-creator`,
`skill-installer`, `imagegen`, `review-agent`, and `create-statusline`. The last two
were on disk but not in this session's advertised skill list; presence on disk does
not guarantee availability in every client. They were not modified or duplicated.

This session also advertises plugin skills for Canva, documents/PDF/presentations,
Google Drive, Pages, Sites, spreadsheets, plugin management, templates,
visualizations, and Work pets. They remain unchanged. Most are unrelated to this
setup; image generation may help future lore visuals, while available browser and
GitHub tools can assist development without adding more skills.

No application runtime, AI-provider integration, Obsidian connector, database MCP,
VPS access, automated browser suite, or remote CI is configured by these skills.
See [environment and remaining tools](development-workflow.md) and
[agent invocation and limitations](codex-agent-roles.md).
