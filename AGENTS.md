# Fantasy OS development rules

Fantasy OS is a private worldbuilding application. The current repository is
development setup only; implement application features only when requested.

- The primary Codex session is lead architect. Preserve agreed architecture;
  document material decisions before changing component contracts. Planned stack:
  mobile-first PWA, FastAPI, LangGraph, Obsidian Markdown, PostgreSQL and semantic search.
- Develop securely by default: enforce authentication and resource authorization,
  validate untrusted input, use least privilege, and keep credentials server-side.
- Preserve the user's lore, filenames, links, metadata, and revision history.
  Never silently rewrite, delete, or resolve conflicting lore.
- Keep canon and drafts separate in storage, retrieval, workflows, and UI.
  AI output is a proposal; promotion requires explicit human approval tied to a revision.
- Add meaningful automated tests with behavior changes. Run relevant checks and
  report exact outcomes and limitations. Never invent passing tests or benchmarks.
- Design for an Ubuntu VPS with 2 vCPU, 4 GB RAM, and 80 GB disk: bounded work,
  concurrency, retries, storage, and model costs; measure before scaling services.
- Obtain approval before destructive operations. Preserve unrelated work and user
  configuration. Never commit secrets, private vault content, or production data.
- End-user UI, validation messages, and accessibility labels must be Turkish.
  Keep code identifiers consistent; preserve lore's original language.
- Keep documentation clear and current. Follow [the workflow](docs/development-workflow.md)
  and [agent ownership rules](docs/codex-agent-roles.md). Assign disjoint write scopes;
  serialize shared contracts, dependency manifests, migrations, and lockfiles.

Use project skills for their stated tasks; see [the inventory](docs/skills-inventory.md).
Development agents are coding collaborators, not Fantasy OS runtime agents.
