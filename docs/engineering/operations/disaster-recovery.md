# Disaster recovery plan

- **Status:** Author-reviewed reference design · **Owner acceptance:** 7 December 2026 · **Platform document.** Single-region, synthetic-data demonstration. The table distinguishes observed drill timings from proposed recovery objectives.
- **Accepted residual risk:** The scratch restore and redeploy drills cover limited failure modes. Live database restore, Firestore recovery and a full rebuild remain unverified. Ledger backups share the project failure domain.

## What can be lost, and what protects it

| Component | Failure | Protection | Measured |
|---|---|---|---|
| Ledger (PostgreSQL on an e2-micro VM) | VM stopped or crashed | after the VM starts, systemd starts the database container; the data is on the persistent disk; the password is read from Secret Manager at boot | **recovery 38 to 40 s** from the start request to healthy (drill 1, run twice); one request returned 503 in 5.27 s on the repeat; the first health probe timed out |
| Ledger | disk or database loss | a daily `pg_dump` to a Cloud Storage bucket with a 14-day lifecycle rule; the VM can create backup objects but not read or delete them | **restore of 54 settlements, equal to live, in 31 s** into a scratch database (drill 3) |
| Event delivery to audit-ai | push paused or failing | Pub/Sub keeps events 24 hours; dead-letter forwarding configured with a five-attempt threshold; the audit claim is keyed on the event id, so a redelivery is a no-op | first delivery **10 s** after restore; the backlog drained within the next minute (drill 2) |
| Assistant state (approvals, claims) | service restart or redeploy | state is in Firestore, not the service | an approval survived a redeploy and posted once (drill 4) |
| Assistant Cloud Run service | bad revision | promotion canary and automated rollback after traffic moves | previous revision back at 100% 16 s after the failed gate ([Drill 6](../../EVIDENCE.md#29-november-2026-a-deliberately-broken-candidate-is-rolled-back-drill-6)) |
| Firestore | regional outage, deletion | no scheduled export or recovery configuration in the foundation | not tested |
| The whole project | deletion | Terraform stacks, scripts and documents are in git; state and data are not | Phase D timed rebuild planned; no result recorded |

## Objectives

| | Target | Basis |
|---|---|---|
| RTO (ledger VM stop) | 2 minutes | drill 1 (110 s whole outage) |
| RTO (rebuild of the whole landscape from git) | to be measured in Phase D (destroy and rebuild, timed) | |
| RPO (ledger) | 24-hour design target | assumes a successful daily dump; actual loss depends on the latest usable backup |
| RPO (approvals, claims) | unset for data loss or regional outage | an assistant redeploy preserved one pending approval while Firestore remained available |

## Procedures

1. **Ledger VM down:** `gcloud compute instances start ledger-db --zone us-central1-a`; wait for `/actuator/health` 200.
2. **Ledger data lost:** follow [Drill 3](../../DRILLS.md#drill-3-restore-the-ledger-from-its-backup) (download the latest dump in Cloud Shell, `gunzip -t`, restore into a scratch database, and compare counts. Restoring over the service database is a separate, untested operator procedure that requires quiescing writers and verifying consistency before reopening).
3. **Audit feed broken:** restore the push endpoint, service account and audience of `audit-settlement-events`; check the dead-letter subscription.
4. **Bad revision:** roll back traffic (see the [release process](release-process.md)).
5. **Project lost:** re-apply the stacks following the [runbook](../../RUNBOOK.md), including project setup, credentials, foundation, service stacks and observability, re-seed, rerun the scenario.

## Gaps

No scheduled Firestore export; backups live in the same project as the data they protect; restoring over the live database is described, not drilled; no multi-region design. These are proposed reference-project gaps for owner acceptance. Production needs approved RTO/RPO, monitored backups and tested recovery across the relevant failure domains.

## Testing the plan

[Drill instructions](../../DRILLS.md) describe procedures. [Drill results](../../DRILL_RESULTS.md) record drills 1–4, including the 29 November repeat of drill 1. [Cloud evidence](../../EVIDENCE.md) records the assistant rollback. [Approval recovery tests](../../../genai-assistant-service/tests/test_approval_recovery.py) exercise restart and concurrent decisions in CI. Full rebuild and live-database restore remain unverified.

The ledger backup and VM definitions are in [ledger Terraform](https://github.com/subhamviky/financial-settlement-platform/blob/ac8c604c50295762bf77019001fe6c46d2630acd/settlement-service/infra/gcp/ledger_vm.tf) and [cloud-init](https://github.com/subhamviky/financial-settlement-platform/blob/ac8c604c50295762bf77019001fe6c46d2630acd/settlement-service/infra/gcp/ledger-cloud-init.yaml). The primary subscription and dead-letter settings are in [audit-ai Terraform](https://github.com/subhamviky/financial-settlement-platform/blob/ac8c604c50295762bf77019001fe6c46d2630acd/audit-ai-service/infra/gcp/main.tf). The [foundation](../../../landscape/foundation/main.tf) defines Firestore and the [promotion workflow](../../../.github/workflows/promote.yml) defines rollback.
