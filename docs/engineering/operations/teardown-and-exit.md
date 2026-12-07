# Teardown and exit plan

- **Status:** Draft 2026-11-28, awaiting owner review · **Scope:** synthetic-data reference landscape. This is a planned procedure. A completed teardown and timed rebuild have no recorded result in the reviewed evidence.

The owner plans to destroy the Terraform-managed landscape on **1 February 2027**, when the GCP free plan is expected to expire. Complete the evidence snapshot before starting teardown.

## Before destroying

| Keep | How |
|---|---|
| Source, tests, stack definitions and build references | Record repository revisions and required configuration inputs. Keep secret values out of the evidence. |
| Cloud scenario and gate runs | Preserve run IDs and sanitized summaries. [Cloud evidence](../../EVIDENCE.md) includes the recorded rollback. |
| Model comparisons and measurements | Preserve [evaluation results](../../EVALUATION_REPORT.md) and the linked captures. |
| SLO and metric observations | Preserve the dated [Cloud Monitoring captures](../../EVIDENCE.md). |
| Drill results and timings | Preserve [recorded drills](../../DRILL_RESULTS.md). Add teardown and rebuild timings after execution. |
| Terraform state | Confirm each stack has readable state and record backend locations. Keep any working copy access-controlled and outside the public snapshot. |

## Planned order

1. Pause the three configured Scheduler jobs and stop new cloud workflow dispatches. Use the [runbook](../../RUNBOOK.md#9-teardown) and an operator identity that remains available after WIF removal.
2. Destroy the observability stack, assistant, O2C, audit-ai, reconciliation and settlement, in that order, using the state for each stack.
3. Destroy the foundation last. It owns Firestore, the shared state bucket, WIF pool and provider, and the Gemini Secret Manager entry. If foundation state is in the bucket it will destroy, move that state to an access-controlled backend outside the destruction scope before this step. [State migration script](../../../landscape/move-state.sh) moves state into the shared bucket and can leave local copies. [Foundation Terraform](../../../landscape/foundation/main.tf) configures deletion of Firestore and the state bucket.
4. Remove landscape-specific GitHub Actions variables and secrets in the four repositories where present. Decide separately whether to retain or revoke the independent Gemini API key. Deleting the Secret Manager entry leaves that credential valid.

## Verification to record after teardown

Record the target project, stack destroy outcomes and remaining inventory. Check Cloud Run, VM instances and disks, Firestore, both buckets and retained copies, Artifact Registry, Scheduler, Pub/Sub, secrets and WIF. Check repository Actions variables and secrets against the landscape inventory. Account separately for logs, retained Terraform state, backups and any provider-side retention. If project deletion is part of the owner-approved exit, verify it separately. Record failures, retained assets and cleanup ownership.

## What changes after exit

Cloud-target [landscape-gcp](../../../.github/workflows/landscape-gcp.yml), [ops](../../../.github/workflows/ops.yml) and [promote](../../../.github/workflows/promote.yml) require the deployed project. The local scenario with stand-ins, unit and adversarial tests, mock-provider tests and local release gate remain usable with their dependencies.

## Rebuild

Use the [runbook](../../RUNBOOK.md) to recreate the project resources, configure credentials, rebuild or fetch images, apply the stacks, seed synthetic data and rerun the scenario. Record the elapsed time and evidence in [drill results](../../DRILL_RESULTS.md) after execution.
