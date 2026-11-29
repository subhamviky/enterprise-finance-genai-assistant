# Teardown and exit plan

- **Status:** Draft 2026-11-28, awaiting owner review · **Platform document.** The cloud project exists to produce evidence. When that is done, the evidence is snapshotted and the infrastructure destroyed from code.

## What outlives the cloud

The repositories, the Terraform stacks, the tests, the documents, the captured evidence and the case studies. Nothing about the project depends on the cloud project still existing.

## Before destroying (snapshot)

| Keep | How |
|---|---|
| Scenario summaries and the final green run | the workflow run page and its summary, saved as images or text under `docs/assets/evidence` |
| Evaluation results (multi-trial reports, model comparison, measurements) | the JSON reports and `docs/EVALUATION_REPORT.md` |
| SLO screenshots and the metrics explorer view | Cloud Monitoring screenshots |
| Drill results and timings (including a timed destroy and rebuild) | `docs/DRILL_RESULTS.md` |
| Terraform state | **done on 29 November 2026**: all seven stacks (foundation, settlement, reconciliation, audit, o2c, assistant, observability) keep their state in `gs://<project>-tfstate/<stack>/default.tfstate` (`landscape/move-state.sh`), so the destroy is repeatable from any shell; re-run the script after adding a stack |

## Order of destruction (reverse of creation)

1. Pause the three Cloud Scheduler jobs.
2. `terraform destroy` per stack, in reverse order: the observability stack, the assistant, order-to-cash, audit-ai, reconciliation, settlement (ledger VM, backup bucket, secrets), then the foundation.
3. Delete the repository variables and secrets in the four GitHub repositories.
4. Delete the Workload Identity Federation provider and pool, and the model API key's secret.

## Verification after teardown

`gcloud run services list`, `gcloud compute instances list` and `gcloud firestore databases list` return nothing; `gh variable list` is empty in each repository.

## What stops working in the repositories

The `landscape-gcp` cloud target, `ops` and `promote` need the project; the local target of `landscape-gcp` (emulators, stand-ins), all unit and adversarial tests, the Terraform mock-provider tests and the release gate keep working. The README states this so a reader does not take a red cloud job for a defect.

## Rebuild

RUNBOOK sections 1 to 8 recreate everything from git; the timed rebuild is recorded in the drill results once it has been run.
