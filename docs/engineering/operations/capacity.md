# Capacity

- **Status:** Draft 2026-11-28, awaiting owner review · **Platform document.** What the deployment can carry, what breaks first, and what has not been measured. There is no load test: these are limits and observations, not measurements under load.

## Shape of the deployment

| Resource | Shape |
|---|---|
| Cloud Run (5 services) | minimum 0, maximum 1 instance, CPU only during requests, 512 MiB, never public |
| Firestore | one database, collections per service |
| Ledger VM | one e2-micro, no external address, PostgreSQL in a container, daily `pg_dump` |
| Pub/Sub | settlement events with a dead-letter topic |
| Cloud Scheduler | three jobs (settlement maintenance, reconciliation run, O2C combined job) |
| Model | a hosted Gemini model selected by `LLM_MODEL_ID` |

## What breaks first

1. **The model's rate limits** (requests per minute and per day, tokens per minute, differing by model): live evaluation is paced and spread across days; the service degrades to the verified facts when a call fails; a run stops on a 429.
2. **Cold starts:** the first request after idle waits for an instance (and, for settlement, a database connection within 5 s).
3. **One instance, per-tenant share of 4 of 8 in flight:** a fifth concurrent request from one tenant is refused with a retryable 503.
4. **Seeded stock and ledger balances** drain with scenario runs (the payer alternates between two accounts; stock tops up once per UTC day).
5. **The e2-micro's 1 GB of memory** bounds the ledger database's size and concurrent connections.
6. **Firestore's daily read and write allowance** would be reached first by a load test; none has been run.

## What one request costs the model

One to three model calls and a few hundred to a few thousand tokens. The intent step is read by rules for a plain request, which removes one call (measured live on `gemini-3.5-flash-lite`: 2 to 1 calls and 23 to 30% fewer tokens, about 760 to 960 tokens per plain request; `docs/EVALUATION_REPORT.md`). The `assistant_tokens` and `assistant_answers` metrics give the live distribution once there is traffic.

## What a larger sizing would have to answer

Requests per day and peak concurrency per customer; tokens per request and the chosen model's rate limits at that volume; Firestore operations per request; the ledger's instance class, standby and backup retention; log volume.
