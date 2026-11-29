# 0013: A latency objective measured the scheduler's calls, not the users'

- **Date of the work:** 2026-11-29
- **Severity:** SEV-4 (see README)
- **Status:** Actions complete
- **Authors:** repository owner, with Claude

## Summary

Reconciliation's latency objective (95% of requests within 1 second) read Cloud Run's own request-latency metric, which has no path label. The service also serves a Cloud Scheduler call, `/jobs/scheduled`, every few minutes; each call takes 2.3 to 2.6 seconds. In a 24-hour sample all 96 of those calls were over a second and none of the roughly 140 user-facing requests were, so about two thirds of what the objective counted was background work and the objective stood at -707% of its error budget.

## Impact

None on users: every user-facing path answered within a second. The SLO page showed a service out of budget for a reason unrelated to its users, and a fast-burn alert had fired and cleared between about 12:46 and 12:58 IST.

## Timeline

- 27 Nov: the SLOs are created; settlement and reconciliation get a latency objective because no model is in their path.
- 29 Nov: the SLO overview shows reconciliation out of budget (1 of 2 objectives).
- A query of the service's request lines (`textPayload:"http_request"`, 24 h) showed the slowest 15 requests were all `/jobs/scheduled` at 2.3 to 2.6 s, and a per-path count showed 96 of 96 scheduled calls over one second and 0 slow requests on every other path.
- Fix: a log-based metric of the service's own request lines without the scheduled path, and a new objective `latency-user` on it (Terraform, tested with a mocked provider). A few hours after the apply the page showed 100% of the budget and no alert.

## Root cause

1. The objective was chosen per service ("no model in the path, so a latency objective") without asking what else the service's request stream contains.
2. Cloud Run's metric cannot separate a background call from a user call, so the objective could not be right for this service as built.
3. Low user traffic made the scheduled calls the majority of the stream.

## Detection

Reading the SLO page after deliberate traffic; a path-level query of the request lines found the cause in two commands.

## What went well

The objective did its job: it showed a mismatch between what was promised and what was measured. The request lines carried the path and milliseconds, so the diagnosis needed no new instrumentation.

## Action items

| Action | Type | Status |
|---|---|---|
| Measure user-facing latency from the service's own request lines, without the scheduled path | prevent | Done |
| Say in the SLO policy why, and note that the metric depends on the log line's format | detect | Done |
| Choose an objective only after listing every kind of request the service receives | prevent | Done (SLO policy) |
| Watch the scheduled call separately (a few seconds, must not fail) | detect | Open (considered) |
