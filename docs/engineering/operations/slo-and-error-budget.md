# Service level objectives and error-budget policy

- **Status:** Author-reviewed reference design · **Owner acceptance:** 7 December 2026 · **Owner:** repository owner · **Monitoring configuration and tests:** [observability Terraform](../../../landscape/observability/main.tf) and [mock-provider tests](../../../landscape/observability/tests/slos.tftest.hcl) · **Platform document**: applies to all five services.
- **Accepted residual risk:** Sparse traffic limits reliability estimates. Reconciliation latency depends on request log format, and notification delivery remains unverified.

## Objectives

| Service | SLI | Objective | Window |
|---|---|---|---|
| each of the five (assistant, settlement, reconciliation, audit-ai, O2C) | availability: Cloud Run requests whose response code class is other than 5xx, including 4xx; excludes failures that never enter this metric | **99%** | 28 days, rolling |
| settlement-service | latency: requests answered within 1 s, from Cloud Run's request latencies | **95%** | 28 days, rolling |
| reconciliation-service | latency: requests counted by the service HTTP log metric within 1 s, excluding text lines matching `/jobs/scheduled`. The sample also includes API and Pub/Sub requests | **95%** | 28 days, rolling |
| genai-assistant-service, audit-ai-service, O2C | **no configured latency objective**; dependency latency is a design consideration | n/a | |

The assistant's model use is watched with a different signal: the **degraded-answer rate** (`assistant_answers` with `degraded=true`) and tokens per request (`assistant_tokens`), which are indicators without targets. The dated capture confirms the answer counter; token distribution and notification delivery have no separate validation capture in this evidence. `degraded=true` includes fallback and can also reflect missing evidence.

## Alerts

A fast-burn alert on every SLO: the error budget burning ten times too fast over one hour (`select_slo_burn_rate(..., "1h") > 10`). No notification channel is configured by default (nothing is sent; alerts show in the console); pass `notification_channels` to the stack to send them.

## Proposed operator error-budget policy

This table is a manual operating decision for the synthetic reference project. The promotion workflow checks the candidate scenario and does not enforce these budget bands.

| Budget remaining | What we do |
|---|---|
| more than 50% | normal work; use [assistant promotion](../../../.github/workflows/promote.yml) for assistant changes |
| 25% to 50% | no new risky changes; read the cause of the spend (the correlation id, [trace_check.sh](../../../landscape/trace_check.sh)); fix reliability defects before features |
| under 25% | freeze feature changes to the affected service; only fixes, rollbacks and reliability work ship; write a [post-incident review](../postmortems/README.md) if a single event spent more than 10% |
| exhausted | if the burn is attributable to a release, roll back to a known-good revision; otherwise mitigate the cause; the freeze stays until the rolling window recovers or the owner records an explicit exception |

Deliberate failure drills spend budget by design. Record them in [drill results](../../DRILL_RESULTS.md). Treat planned drill spend as a manual policy exception. Measurements and alerts still include it. The 27 November 2026 capture after the ledger outage showed 40.7% of the settlement availability budget and 60.5% of the latency budget remaining. [Settlement capture](../../EVIDENCE.md#27-november-2026-service-level-objectives-on-settlement-service)

## Limits of these numbers

Traffic is a scenario run's few dozen requests, so a single failure moves a percentage by a lot. The objectives demonstrate the mechanism, not a service's true reliability. With real traffic the targets, windows and burn-rate thresholds must be re-derived from user journeys.

## Review

Quarterly in a real team; here, before the Phase D evidence capture and again at teardown.

## Why reconciliation's latency objective is measured differently (29 November 2026)

The first version measured reconciliation on Cloud Run's own latency metric, like settlement. On 29 November it was at -707% of its budget although the listed non-scheduled paths had no requests over one second in the 24-hour sample. The request logs showed why: the Cloud Scheduler call `/jobs/scheduled` (poll the settlement feed, retry ledger postings, pull the dead-letter subscription) runs every few minutes, takes 2.3 to 2.6 seconds, and was 96 of 96 requests over one second in a 24-hour sample, about two thirds of all requests; the other paths (`/service/v1/exceptions`, `/service/v1/lines/...`, `.../resolve`, `/api/v1/statements`, `/pubsub/bank-lines`) had none. Cloud Run's metric has no path label, so the objective could not exclude it. The objective now reads a log-based metric of the service's own request lines without the scheduled path. The scheduled call is background work and remains in the availability SLI. Review its latency and failures separately through request logs. Verified on 29 November 2026: a few hours after the change the objective showed 100% of its budget with no alert ([cloud evidence](../../EVIDENCE.md#29-november-2026-evening-the-reconciliation-latency-objective-after-the-fix), [post-incident review 0013](../postmortems/0013-latency-objective-measured-the-wrong-requests.md)). Consequence to remember: the metric depends on the request line's format (the reconciliation service request logger); a change to that line must keep the `"ms"` field last.

