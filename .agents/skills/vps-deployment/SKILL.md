---
name: vps-deployment
description: Plan, review, or perform an explicitly requested Fantasy OS deployment to the 2 vCPU, 4 GB RAM, 80 GB Ubuntu VPS, including resource limits, backups, and rollback.
---

# VPS deployment

## Boundaries

Preparing configuration does not authorize a live deployment. Confirm the target
and existing authorization before remote mutation. Obtain approval for destructive
migrations, deletion, or service/data replacement. Never provision infrastructure
or change local/global credentials as an incidental step.

## Workflow

1. Inspect the chosen release, Ubuntu version, existing services, resource use,
   exposure, and deployment method. Do not assume Docker or a clean host.
2. Budget within 2 vCPU, 4 GB RAM, 80 GB disk including OS, PostgreSQL, workers,
   indexes, assets, logs, and backups; retain explicit headroom. Bound workers,
   DB connections, queue size, retries, and log/asset retention.
3. Prefer a small service set, non-root execution, private database binding, TLS,
   restricted ingress, runtime secrets, health checks, and restart limits.
   Do not run local image/LLM inference without measured feasibility.
4. Prepare reproducible artifacts and a migration plan. Verify a restorable backup
   before risky changes; distinguish code rollback from data recovery.
5. On authorized deployment, execute in bounded stages, check health and resources,
   and stop or roll back on defined failure thresholds. Record the release revision.

## Validation

Validate configuration locally; use staging or disposable data for migration and
restore rehearsals. Measure peak memory/CPU/disk under representative load before
claiming capacity. Verify TLS, private DB exposure, restart, backup restore, and
rollback where access permits; report every unperformed check.
