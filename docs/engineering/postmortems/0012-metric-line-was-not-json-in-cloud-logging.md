# 0012: The log-based metrics saw nothing because the answer line was plain text in Cloud Logging

- **Date of the work:** 2026-11-29
- **Severity:** SEV-4 (see README)
- **Status:** Actions complete after the fix is promoted
- **Authors:** repository owner, with Claude

## Summary

The log-based metrics `assistant_answers` and `assistant_tokens` (created on 29 November) showed "No data" in Metrics explorer after a full passing scenario run. The assistant's one-line-per-answer record was written through the `uvicorn.error` logger, whose formatter prefixes `INFO:     `. On Cloud Run such an entry is plain text (`textPayload`), not JSON (`jsonPayload`), so the metrics' filter on `jsonPayload.event` never matched.

## Impact

None on users. The metrics Phase B listed as a leftover were not producing data until fixed.

## Timeline

- 28 Nov: the answer line and the metrics are written and merged. The unit test reads the line from the logger (`caplog`) and passes.
- 29 Nov 11:50 IST: the metrics are created by Terraform and appear, enabled, on the Log-based metrics page with usage 0 B.
- 29 Nov 13:07 IST: a full cloud scenario passes; Metrics explorer, last hour, shows "No data is available for the selected time frame".
- Reading the code showed the logger prefix; the line is now written to stdout as a bare JSON object, and the test reads stdout.

## Root cause

1. The test asserted on what the code handed to the logger, not on what Cloud Logging receives.
2. The same logger carried the request lines that `trace_check.sh` finds; its query already falls back to `textPayload`, which hid the difference.
3. The metrics could only be verified after being applied in the real project, with real traffic.

## Detection

A deliberate look at the metric after a green run, as the evidence step required.

## What went well

Nothing unsafe depended on the metric; it was found by the evidence step before anyone relied on it.

## Action items

| Action | Type | Status |
|---|---|---|
| Write the line as bare JSON on stdout | prevent | Done |
| Test the emitted line (stdout), not the logger | prevent | Done |
| Confirm the metric shows data after the fixed revision is promoted | detect | Open (next promote) |
