# Evidence from the running cloud

Dated captures from the real Google Cloud project (GCP-02). Each entry says what it shows and how to read it; nothing here is staged: the numbers are what the console displayed.

## 27 November 2026: service level objectives on settlement-service

![Settlement-service SLOs, Cloud Monitoring, status calculated at 5:50 PM GMT+5](assets/evidence/slo-settlement-2026-11-27.png)

Cloud Monitoring, Services, `cr-settlement-service`: two SLOs created by Terraform (`landscape/observability`) from Cloud Run's own request metrics, with a fast-burn alert on each, none firing.

| SLO | Error budget left |
|---|---|
| 99% of requests are not server errors (28 days) | 40.7% |
| 95% of requests answered within 1000 ms (28 days) | 60.5% |

How to read it. The budget that is already spent comes from the ledger-database outage of drill 1 the same afternoon (`DRILL_RESULTS.md`): requests failed or waited for the 30-second connection timeout, counting both as errors and as slow. This landscape sees little traffic (a scenario run is a few dozen requests), so a short outage is a visible share of 28 days; the percentages swing a lot on a handful of requests and should not be over-read. As normal traffic passes, the budget recovers: a second capture some days later shows that.

What it shows about the practice: reliability is stated as an objective with a measurable budget, built as code on Cloud Run's own metrics, and a deliberate failure is visible in it.

## 27 November 2026: an approval survives a redeploy (drill 4)

A proposal was made at 13:32 UTC on revision `genai-assistant-service-00018-nww`; the assistant was redeployed to `00019-h48` while it waited; about 12 minutes later a second person approved it on the new revision. The write-off (adjustment `fac0744b-…`) was posted once and read back from the ledger, the reconciliation exception `BANK-ffe4a6-2` was RESOLVED, and the replay of the same approval was refused. Run `scenario-ffe4a6`; steps and numbers in `DRILL_RESULTS.md`.

What it shows about the practice: state that a human decision depends on is kept outside the service, so a release in the middle of an approval is routine; and the claim is proven both in CI (a second instance on the same state) and on the real cloud.

## 29 November 2026: a deliberately broken candidate is rolled back (drill 6)

![The promote run with a broken candidate, 29 November 2026](assets/evidence/promote-broken-run-2026-11-29.png)

The `promote` workflow on `main` with `break` ticked (run 46223374049). The candidate `c23374049` got 10% of traffic, the 14-step scenario ran against its tag URL, steps 1 to 4 passed (orders paid, audit flag, the statement) and step 5 failed because the candidate's reconciliation URL pointed nowhere. `rollback` put `c22608478` back at 100% and `restore-template` restored the real setting. Timings: the failed gate ended 04:09:31 UTC and the rollback finished at 04:09:47 UTC (16 s).

What it shows about the practice: a change is exposed to a fraction of traffic behind a gate that localises the failure, and the pipeline undoes a bad one on its own, within seconds, and leaves the configuration clean.

## 29 November 2026: the assistant's answers as a metric, and a full trace

![assistant_answers by label, Cloud Monitoring, 29 November 2026](assets/evidence/assistant-answers-metric-2026-11-29.png)

The log-based metric `assistant_answers`, created by Terraform from the assistant's one JSON line per answer, after the scenario ran on the promoted revision `genai-assistant-service-c41363157`. The breakdown shows what the metric can answer: how many requests of each `intent` and `status` (AWAITING_APPROVAL, COMPLETED, REFUSED), how many were `degraded` (the deterministic fallback replaced the model), and whether the intent was read by `rules` or by the `model`.

How to read it. The first attempt showed "No data": the answer line was written through the web server's logger, which prefixes `INFO:     `, so Cloud Run stored it as plain text and the metric's filter on the JSON field never matched. The line is now a bare JSON object on stdout (post-incident review 0012). A metric is only as good as the check that it shows data.

**One id through all five services** (`landscape/trace_check.sh scenario-2d3677`, the passing 14-step scenario of 29 November):

```
o2c-agent-service-dev        20 entries
settlement-service           31 entries
audit-ai-service             10 entries
reconciliation-service       13 entries
genai-assistant-service      59 entries
OK: scenario-2d3677 appears in all five services
```

## 29 November 2026: service level objectives across the landscape

![SLO overview, 5 services, 29 November 2026](assets/evidence/slo-overview-2026-11-29.png)

![reconciliation-service SLO page, 29 November 2026](assets/evidence/slo-reconciliation-2026-11-29.png)

Five services, no SLO alert firing at the time, one service out of budget: `reconciliation-service`. Its availability objective (99% of requests not server errors) has 77.8% of its budget left; its **latency objective (95% of requests within 1000 ms) is out of budget at -707%**, and the alerts timeline shows a service alert between about 12:46 and 12:58 IST that cleared.

How to read it, honestly. Traffic is a few dozen requests per scenario run, so a handful of slow requests (a cold start after idle, the first Firestore transaction on a new instance, several scenario runs and gate runs in the same hour) moves a percentage by a lot. The number shows the mechanism works and that this objective is the one at risk; it does not yet say which requests were slow or why. That is an open investigation, recorded in the action list of the engineering notes, not a conclusion.

## 29 November 2026: the ledger outage, repeated (drill 1)

With the ledger VM stopped, settlement-service's health probe answered `503` (27 November: `000`, no answer within 10 s), one request answered `503` in 5.27 s, and the service was healthy again 38 s after the start request; the 14-step scenario then passed with a balanced ledger. The output of the run is in `docs/DRILL_RESULTS.md`.

What it shows about the practice: a failure found by a drill (requests hanging for 30 s) was turned into a one-line configuration change with a test, and the same drill, repeated, shows the change worked in the real system.

## 29 November 2026 (evening): the reconciliation latency objective after the fix

![reconciliation-service SLOs after the change, 29 November 2026](assets/evidence/slo-reconciliation-after-fix-2026-11-29.png)

The same service page some hours after the new objective was applied. The latency objective now reads "95% of user-facing requests answered within 1000 ms" from a log-based metric that leaves out the scheduler's `/jobs/scheduled` call: **100% of its error budget remains and no alert fires**, where the objective on Cloud Run's own metric had been at -707%. Availability: 79.65% of its budget left, no alert.

How to read it. Nothing about the service changed; the measure did. Every user-facing path had answered within a second all along, and the scheduled 2.5-second maintenance call was the whole of the problem (post-incident review 0013). The 100% is a few hours of data, not a track record: it shows the objective is now about the right requests, not that the service is fast under load.

