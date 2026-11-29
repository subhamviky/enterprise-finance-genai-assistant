# 0011: A broken setting left in the service template made a normal candidate fail the gate

- **Date of the work:** 2026-11-28 to 2026-11-29
- **Severity:** SEV-4 (see README)
- **Status:** Actions complete
- **Authors:** repository owner, with Claude

## Summary

The `promote` workflow's break drill sets `RECONCILIATION_API_URL=https://reconciliation.invalid` on its candidate. The first break run (28 November, 04:54 UTC) failed at `shift10` because of an earlier bug of mine (review 0008), so the `rollback` job that restores the setting never ran. The broken value stayed in the Cloud Run service template, and every later deploy inherited it. A normal candidate on 29 November (03:48 UTC) therefore passed steps 1 to 4 of the gate and failed step 5, "reconciliation-service did not answer", although its code was fine.

## Impact

None on users: the previous revision kept serving 100% and the gate rolled the candidate back. It cost about an hour of diagnosis and a failed good run.

## Timeline

- 28 Nov 04:54 UTC: a promote run with break ticked fails at `shift10` (empty previous revision, review 0008). `rollback` is skipped because it only runs after `shift10` succeeds, so the template keeps the `.invalid` URL.
- 28 Nov to 29 Nov 01:29 UTC: three normal runs fail at step 1 on spent stock (reviews 0002 and 0008), before the stale URL can matter.
- 29 Nov 03:48 UTC: a normal run, stock restored, passes steps 1 to 4 and fails step 5.
- The correlation id shows the request reached all five services (`trace_check.sh`), which points at a wrong dependency address rather than a network or permission fault; comparing the serving revision's environment with the candidate's shows `RECONCILIATION_API_URL=https://reconciliation.invalid` only on the candidate.
- Fix: the setting restored by hand; `promote.yml` now sets the URL explicitly on every deploy, and a `restore-template` job restores it after every break drill whatever happened above. The next normal run (03:56 UTC) and the next break run (04:07 UTC, with `restore-template` green in 12 s) behave as designed.

## Root cause

1. A drill that changes shared configuration had its clean-up inside a job that only runs on the happy path of the drill.
2. A deploy inherits the environment of the service template unless it overrides it, so a fault left there is invisible in the deploy's own summary ("deliberately broken: false").
3. The workflow could not be run locally; the first real run of each path was the test.

## Detection

The gate itself: a step-5 failure that named the dependency. The correlation id and the environment comparison made the cause obvious in minutes.

## What went well

The canary and the rollback behaved correctly while the cause was wrong; nothing was served from the candidate. The gate localised the fault (steps 1 to 4 passed).

## Action items

| Action | Type | Status |
|---|---|---|
| Set the reconciliation URL explicitly on every deploy | prevent | Done |
| `restore-template` job after every break drill, `always()` | mitigate | Done |
| Show the candidate's key environment values in the deploy summary | detect | Open (considered) |
