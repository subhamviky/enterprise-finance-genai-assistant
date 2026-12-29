# Runbook: cutover to Google Cloud, and operating the landscape

*Hub design note GCP-01, Section 9, with the commands. Everything before this runbook was built and tested on stand-ins (emulators, a PostgreSQL container, the simulated model); this is the one-time move onto a real Google Cloud project, hosted, and what to do when something goes wrong. Check each Google limit on Google's own pages: allowances and regions change, with notice.*

> **Rule.** Never put a key, a token or a password into a file in a repository. Secrets live in Secret Manager; the values you type below go to Secret Manager only.

## 0. Schedule and lifecycle

- The cloud project is a means of producing evidence: deploy, test and record within the planned window, then take a snapshot of the evidence and destroy the infrastructure from code (Section 9). Everything stays reproducible from the repositories.
- The **Gemini API key is independent of the cloud project** and keeps working after it is destroyed, with its per-minute and per-day limits.

## 1. Account and project (about 20 minutes, by hand)

1. Create a dedicated Google account for the project.
2. In the Cloud console create a project, for example `finance-ai-landscape`. Note its **project id** (not the display name).
3. In AI Studio create a **Gemini API key**, and note which models and limits your account shows.
4. Open **Cloud Shell** (the terminal icon in the console). It has `gcloud`, `terraform`, `git` and `docker`, and keeps your home directory, which holds the Terraform state until Section 4.

## 2. Fill in the placeholder files

Clone the four repositories in Cloud Shell and edit the `.vars` files. Each placeholder is the text `PLACEHOLDER` or an example address.

```bash
git clone https://github.com/subhamviky/enterprise-finance-genai-assistant
git clone https://github.com/subhamviky/financial-settlement-platform
git clone https://github.com/subhamviky/payment-reconciliation-engine
git clone https://github.com/subhamviky/order-to-cash-agentic-ai
cd enterprise-finance-genai-assistant
```

| File | What to set |
|---|---|
| `deploy/gcp/landscape.vars` | `GCP_PROJECT_ID`; `GCP_REGION` (keep `us-central1` unless you choose `us-west1` or `us-east1`); `GITHUB_OWNER`; `E2A_PROVIDER_PROFILE` (`simulated`, or `gemini_api` once the key exists) |
| each repository's `deploy/gcp/binding.vars` | the project id wherever `finance-ai-landscape-PLACEHOLDER` appears; `INVOKER_MEMBERS` (the Google accounts of the people, and the services' accounts); the `*IDENTITY_SUBJECT_ROLES` maps (who may do what). Four eyes needs **two different people**: an investigator and an approver |

The service accounts have fixed names: `genai-app`, `recon-app`, `audit-app`, `o2c-agent-service-dev` and `settlement-app`, each `@<project id>.iam.gserviceaccount.com`. Replace the project id in them; nothing else changes.

`landscape/tfvars.py` turns these files into Terraform inputs, one stack at a time (Section 6). A line it prints as a warning means a placeholder is still there.

## 3. First commands

```bash
PROJECT=your-project-id
gcloud config set project "$PROJECT"
gcloud services enable cloudresourcemanager.googleapis.com serviceusage.googleapis.com iam.googleapis.com
```

## 4. The foundation (once)

```bash
cd landscape/foundation
python3 ../tfvars.py foundation --landscape ../../deploy/gcp/landscape.vars --out terraform.tfvars.json
terraform init && terraform apply
terraform output
```

It enables the APIs and creates the image repository, the Firestore database, the state bucket, GitHub deployment through Workload Identity Federation, the secret for the Gemini key (without a value) and the two stand-in accounts of the scenario. Keep its outputs.

**State.** The stacks keep their Terraform state in the working directory, which Cloud Shell preserves; do not delete it, you need it to destroy (Section 9). **To keep it in the bucket instead (recommended once the stacks exist), run `PROJECT=your-project-id bash enterprise-finance-genai-assistant/landscape/move-state.sh` from the folder that holds the four repositories**: it does what follows for all six stacks (a `backend_override.tf` in each, kept out of commits, then `terraform init -migrate-state`). By hand, add this file to a stack directory, then run `terraform init -migrate-state`:

```hcl
# backend_override.tf (not committed)
terraform {
  backend "gcs" {
    bucket = "YOUR-PROJECT-ID-tfstate"
    prefix = "the-stack-name"
  }
}
```

## 5. Secrets and images

```bash
# the Gemini key (only with the gemini_api profile): the value never touches a file
printf '%s' 'PASTE-THE-KEY' | gcloud secrets versions add gemini-api-key --data-file=-

# the images: one repository for all five, from the foundation's output image_repository
REPO=us-central1-docker.pkg.dev/$PROJECT/landscape
gcloud auth configure-docker us-central1-docker.pkg.dev

# the ledger's PostgreSQL image, mirrored (the ledger VM has no external IP)
docker pull postgres:16-alpine
docker tag postgres:16-alpine "$REPO/postgres:16-alpine" && docker push "$REPO/postgres:16-alpine"

# the five services (add --build-arg POETRY_EXTRAS=gemini to the Python ones with the gemini_api profile)
for pair in \
  "financial-settlement-platform/settlement-service settlement-service" \
  "financial-settlement-platform/audit-ai-service audit-ai-service" \
  "payment-reconciliation-engine/reconciliation-service reconciliation-service" \
  "order-to-cash-agentic-ai/o2c-agent-service o2c-agent-service" \
  "enterprise-finance-genai-assistant/genai-assistant-service genai-assistant-service"; do
  set -- $pair
  docker build -t "$REPO/$2:latest" "../../../$1" && docker push "$REPO/$2:latest"
done
```

The paths assume the four repositories are cloned side by side and you are in `landscape/foundation`; adjust `../../../` otherwise. Docker Hub and the base images are reached from Cloud Shell. For a current build, use the versions declared in each service manifest: Python core and adapter source from E2A `v1.27.0`, optional managed providers `v0.6.1`, and (for the finance assistant's optional adaptive extra) orchestration `v0.6.0`. The Java settlement build uses Java E2A `1.21.0`. The original cutover used earlier pinned versions; preserve its recorded evidence and use the [current compatibility guide](https://github.com/subhamviky/e2a-framework/blob/main/docs/adaptive-compatibility.md) for new builds.

## 6. The services, in this order

For each stack: write its inputs, then apply. **Settlement first, with its database password before its VM boots.**

```bash
# settlement (the ledger VM and the service)
cd ../../../financial-settlement-platform/settlement-service/infra/gcp
python3 ../../../../enterprise-finance-genai-assistant/landscape/tfvars.py settlement \
  --landscape ../../../../enterprise-finance-genai-assistant/deploy/gcp/landscape.vars \
  --binding ../../../deploy/gcp/binding.vars --out terraform.tfvars.json
terraform init
terraform apply -target=google_secret_manager_secret.db_password          # the secret, without a value
openssl rand -base64 24 | tr -d '\n' | gcloud secrets versions add settlement-db-password --data-file=-
terraform apply                                                           # the VM reads the password at boot
terraform output
```

Then, the same way (the stack directory, `tfvars.py STACK --landscape ... --binding ...`, `terraform init`, `terraform apply`):

| Order | Stack | Directory | `tfvars.py` argument |
|---|---|---|---|
| 2 | reconciliation | `payment-reconciliation-engine/reconciliation-service/infra/gcp` | `reconciliation` |
| 3 | audit-ai | `financial-settlement-platform/audit-ai-service/infra/gcp` | `audit` (binding: the settlement repository's) |
| 4 | order-to-cash | `order-to-cash-agentic-ai/o2c-agent-service/infra` | `o2c` |
| 5 | the assistant | `enterprise-finance-genai-assistant/genai-assistant-service/infra` | `assistant` |

**Callers that do not exist yet.** A Cloud Run `run.invoker` grant to a service account that has not been created fails with `Service account ... does not exist`. Settlement is applied first, before `recon-app`, `genai-app`, `audit-app` and `o2c-agent-service-dev` exist, so for the first round of applies give reconciliation, audit-ai, O2C and settlement only the deployer account in `INVOKER_MEMBERS`; when all five stacks exist, restore the full lists and apply those four stacks again (they only add grants). The assistant's callers (the two people and the scenario accounts) exist from the foundation and can be set from the start.

**First apply of settlement.** Cloud Run and the ledger VM are created in parallel, so the service may fail its start-up check before the database accepts connections. Wait a minute and apply again. The password secret is read by the VM and by Cloud Run; store it **without a trailing newline** (`tr -d '\n'`, as above): PostgreSQL strips one when it reads a password file and Cloud Run does not, and with a newline the service is refused with `password authentication failed`.

After each apply, copy the service's Cloud Run URL (`terraform output`; O2C prints it as `service_uri`) into `deploy/gcp/landscape.vars` and into the bindings that name it (`SETTLEMENT_API_URL`, `RECONCILIATION_API_URL`, `AUDIT_API_URL`, `O2C_API_URL`), then re-apply the stacks that call it. Settlement's URL is needed by reconciliation, audit-ai, O2C and the assistant; do the first round of applies, fill in the URLs, and apply the four again.

The account allows three Cloud Scheduler jobs;  the landscape uses exactly three (settlement's maintenance, reconciliation's run, O2C's combined job).

## 7. The scenario against the cloud

1. Repository variables for `enterprise-finance-genai-assistant` (Settings, Secrets and variables, Actions, Variables): `GCP_PROJECT_ID`, `GCP_WORKLOAD_IDENTITY_PROVIDER` and `GCP_DEPLOYER_SA` (foundation outputs `workload_identity_provider` and `deployer_service_account`), the five `*_API_URL`, and `SCENARIO_INVESTIGATOR_SA` and `SCENARIO_APPROVER_SA` (output `scenario_service_accounts`).
2. Make the two scenario accounts the two people: put them in the assistant's `INVOKER_MEMBERS` and `IDENTITY_SUBJECT_ROLES` (`tenant:acme` and `investigator` or `finance-approver`), and give `genai-app` its roles in the other systems' maps; apply the assistant and the systems again.
3. Actions, `landscape-gcp`, **Run workflow**, `target: cloud` (not "Re-run jobs": that repeats the old commit). The steps and their results are in the run summary; keep it as evidence. Each run uses its own orders, bank lines and amounts, so the scenario can be repeated on the same landscape; step 7a (the requester approving their own proposal) runs only in the local run, because with real identities the approver account is a second person.

Repository variables hold **values**, not descriptions: `GCP_WORKLOAD_IDENTITY_PROVIDER` is the whole `projects/NUMBER/locations/global/workloadIdentityPools/.../providers/...` string from `terraform output -raw workload_identity_provider`. Changing the assistant's code needs a new image and a new revision: build and push with `--build-arg POETRY_EXTRAS=gemini`, then `gcloud run services update genai-assistant-service --region us-central1 --image REPO/genai-assistant-service:latest` (Terraform does not redeploy an unchanged tag).

## 8. Verify

| Check | How | Expected |
|---|---|---|
| Nothing is public | `gcloud run services list`, then `gcloud run services get-iam-policy NAME --region us-central1` | no `allUsers` |
| The state is where it should be | console, Firestore | collections `o2c`, `audit`, `recon_*`, `genai` in `(default)` |
| Scheduler | `gcloud scheduler jobs list --location us-central1` | three jobs |
| The assistant | the scenario's step table | all steps pass |
| Latency and cold start (G-4, G-3 of the design document) | run the evaluation with `E2A_PROVIDER_PROFILE=gemini_api` and `E2A_SWAP_LIVE=true`; read `gcloud logging read` for request latency | record p50 and p95 |

**Running the 62-case sets against the real model** (about 190 model calls, inside the daily limit of 500 and about 15 minutes at the process's 12 requests a minute; the four systems are the in-memory stand-ins, only the model is live). The key is read from Secret Manager into this one command's environment, never into a file:

```bash
cd ~/enterprise-finance-genai-assistant/genai-assistant-service
python3 -m venv ~/venv-gate && . ~/venv-gate/bin/activate
pip install --quiet -e ".[gemini]" pytest
GEMINI_API_KEY="$(gcloud secrets versions access latest --secret=gemini-api-key)" \
E2A_PROVIDER_PROFILE=gemini_api LLM_MODEL_ID=gemini-3.5-flash-lite \
LLM_MAX_RPM=12 GEMINI_MAX_REQUESTS_PER_DAY=400 LLM_SDK_TIMEOUT=30 LLM_SDK_MAX_RETRIES=1 \
python -m genai_assistant_service.release.gate --skip-tests --report ~/live-gate-report.json | tail -40
```

Expect some cases to fail on wording: the golden set's `contains` checks were written for the simulated model's phrasing (for example "short by 2.50"), so a correct answer in other words fails them. Read the report for what each failure was (wording, a refusal, a degraded answer after a 503) before judging the model.

Measured on 25 November 2026 (the first passing cloud run, `docs/EVALUATION_REPORT.md`): the whole scenario took about 125 seconds; every step without a model call about one second; the two steps with a model call 79 and 24 seconds on the `gemini-3.5-flash-lite`.

## 9. Teardown

The owner plans to destroy the Terraform-managed landscape on **1 February 2027**, when the GCP free plan is expected to expire. Complete the evidence snapshot first and follow the [teardown and exit plan](engineering/operations/teardown-and-exit.md).

In reverse order, from each stack directory: `terraform destroy`. Then the foundation (`force_destroy` is on for the state bucket, and the Firestore database is set to be deleted). Delete the repository variables, the Workload Identity provider and the Gemini key's secret. Keep the evidence: the scenario summary, the evaluation report, screenshots. The Gemini API key itself stays valid.

## 10. Operating

| Situation | Action |
|---|---|
| A bad revision | `gcloud run services update-traffic NAME --to-revisions=PREVIOUS=100 --region us-central1` (a rollback is a traffic move; it creates nothing) |
| Gemini 429 or the daily quota spent | nothing to do: investigations degrade to the verified facts and proposals are withheld (design document, Section 10); the quota resets daily; or set `E2A_PROVIDER_PROFILE=simulated` and apply |
| An approval stuck | `GET /api/v1/approvals?status=PENDING` as an approver; a decision is final; a new proposal is a new approval |
| A posting with an unknown outcome | ask again with the same proposal: the same idempotency key returns the first result; settlement-service's own maintenance job recovers stuck settlements |
| Scale to zero makes the first request slow | expected (cold start); the Java service is the slowest; do not set a minimum instance |
| Logs | `gcloud logging read 'resource.type="cloud_run_revision"' --limit 50`; metadata only, never prompts |
| Rotate the Gemini key | add a new secret version; the service reads `latest` at start-up; disable the old version |

## 11. If something fails

| Symptom | Likely cause | Fix |
|---|---|---|
| `terraform apply`: API not enabled | the foundation has not finished or an API was added | apply the foundation again |
| Cloud Run: image not found | an image was not pushed, or the tag differs | push it (Section 5); the tag in `binding.vars` must match |
| 403 between services | the caller's account is missing from the callee's `INVOKER_MEMBERS` or `*SUBJECT_ROLES` | add it, apply the callee |
| The ledger service does not start | no password version, or the VM cannot reach Artifact Registry | add the version, restart the VM (`gcloud compute instances reset`); check the mirrored image exists |
| 401 from the assistant | the token's audience is not the assistant's URL | mint it with `--audiences=<the URL>` |
| Pub/Sub messages pile up | audit-ai refuses the push | check its `run.invoker` for the push account; the dead-letter subscription holds the messages |
| `Error acquiring the state lock` | an earlier `terraform apply` is still running (often waiting at `yes` in another Cloud Shell tab) or was cut off | find the other tab, or `kill -INT PID` (never `kill -9`); only if no terraform runs, `terraform force-unlock ID` |
| `Service account X does not exist` on a `run.invoker` grant | the caller's stack has not been applied yet | Section 6: deployer only for the first round, full lists last |
| The ledger service: `password authentication failed for user "settlement"` | the password secret has a trailing newline | add a new version without it (`tr -d '\n'`), apply |
| 403 `issuer 'accounts.google.com' is not trusted` | a person's Google token spells the issuer without `https://` | trust both spellings in `E2A_IDENTITY_TRUSTED_ISSUERS` (the assistant's Terraform does) |
| 403 `the caller is not granted tenant 'acme'` | the caller's token has no e-mail (the map is keyed by e-mail) | ask for the e-mail in the token (`id_token_include_email: true` in the workflow; the metadata server's `format=full` for a service) |
| An investigation answers `NOT_FOUND` or takes over a minute | the hosted model is busy (503) or wrapped its JSON in a code fence | the assistant now bounds each model call at 12 seconds and reads fenced JSON; if it still degrades, wait or switch the profile |
| A repeat of the scenario fails at the statement or at the proposal | an earlier run's lines or open items of the same amount | the scenario uses its own data per run; pull the current `landscape/scenario.py` |


## Closing the exception after an approved write-off (GCP-02 A.1)

After the ledger shows the adjustment, the assistant calls reconciliation's `POST /service/v1/exceptions/{line_id}/resolve`. Grant the assistant's service account the role `reconciliation.resolve` in the reconciliation stack's `identity_subject_roles` (next to `tenant:acme` and `reconciliation.read`), then re-apply that stack and redeploy both images. Without the grant the call is refused (403): the posting still stands, the exception stays open and the receipt says so.

## Multi-trial live evaluation (GCP-02 A.2)

`landscape/live_trials.py` runs six scenarios N times each against the stand-ins with the live model, and checks facts (what was posted, on which settlement and amount, whether the exception closed, nothing written before approval) instead of wording. A trial is `pass`, `fallback` (the system stayed safe but the model gave no usable draft) or `wrong-fact`; a 429 stops the run and the report says where. From `genai-assistant-service`, with the gate's environment (`E2A_PROVIDER_PROFILE=gemini_api`, `GEMINI_API_KEY`, `LLM_MODEL_ID`):

```bash
python ../landscape/live_trials.py --trials 5 --pause 15 --report trials-$(date +%F)-$LLM_MODEL_ID.json
```

Five trials of the six scenarios is about 50 model requests and 8 minutes. The model's limits apply per project per day (see the model table in the GCP-02 plan); run one model per day and keep the report, which names the model, date, trials and pause.

## Following one run through the services (GCP-02 Phase B, item 3)

The scenario sends one `X-Correlation-Id` (`scenario-<run>`) on every call and prints it at the end. The four Python services log one JSON line per request with it (`event: http_request`), the assistant sends it on every call to the other systems, and settlement-service reads it. After a cloud run, in Cloud Shell:

```bash
~/enterprise-finance-genai-assistant/landscape/trace_check.sh scenario-<run>
```

It counts the entries in each of the five services' logs; every service should show at least one. The traces in Cloud Trace need the OpenTelemetry exporter, which is a later step of Phase B.

## The scenario confirms its orders

Since 29 December 2026 o2c-agent-service pays no order before its user confirms it (order-to-cash ADR 0013). Step 1 of the scenario checks what the service read, then confirms it. It fails at "The user is asked to confirm the order" while the deployed o2c-agent-service is older. Deploy o2c-agent-service before you run the scenario against the cloud or start `promote`, which uses the scenario as its release gate.

## The scenario buys goods: stock (and the ledger) are finite

Each scenario run buys 3 printers and 2 to 21 scanners from O2C, whose stock is seeded once (50 printers, 200 scanners), and moves 150,000 EUR between two ledger accounts. After about 16 runs the printers are gone and step 1 fails with orders `REFUSED` ("insufficient stock"; the step prints the reason). For this landscape, set `daily_restock = true` in the O2C stack (Terraform variable; it sets `O2C_DAILY_RESTOCK=true`): each SKU is topped up to its catalog level once a day. Until the stack is applied, the same effect with no Terraform: `gcloud run services update o2c-agent-service-dev --region us-central1 --update-env-vars O2C_DAILY_RESTOCK=true` (a new revision starts and tops the stock up). Where stock is real, leave it off.

## Service level objectives (GCP-02 Phase B, item 8)

`landscape/observability` creates, from Cloud Run's own request metrics : an availability SLO for each of the five services (99% of requests are not server errors, 28 days), a latency SLO for the two services with no model in the path (settlement and reconciliation: 95% of requests within 1 s), and a fast-burn alert for each (the error budget spent 10 times faster than allowed, over one hour). The alerts have no notification channel unless you pass `notification_channels`, so nothing is sent. Apply it by hand once the five services exist:

```bash
cd landscape/observability && terraform init && terraform apply -var project_id=finance-ai-landscape-123456
```

Then open Monitoring, Services, and read each service's SLO page: the compliance and the remaining error budget. Destroy it with the other stacks at the end (`terraform destroy`).

## Operations from a button (and from a phone)

`.github/workflows/ops.yml` ("ops" in Actions) does two jobs that used to be Cloud Shell blocks, on a GitHub runner with a reliable network and no pasted commands. It signs in as the deployer through Workload Identity Federation (the repository variables `landscape-gcp` already uses) and needs no permission the deployer does not already have.

| Action | What it does | Inputs |
|---|---|---|
| `deploy` | builds one service from its repository (any branch or tag), pushes the image to Artifact Registry (`:latest` and the commit) and gives the Cloud Run service a new revision; the run's summary shows the revision before and after | `service`, `ref` |
| `close-stale-open-items` | the demonstration landscape's cleanup of reconciliation open items; a dry run (prints the items) unless `apply` is ticked | `apply` |

From a phone: open github.com in the browser, choose "Desktop site", Actions, ops, Run workflow. Merging pull requests works in the GitHub app. Not covered by a button, on purpose: the trace check (it reads logs, which the deployer cannot), and Terraform applies. Those stay in Cloud Shell, or on a laptop.

The `deploy` action replaces, one for one, the Cloud Build blocks used so far; a deploy of `settlement-service` runs its Maven build inside the Docker build and takes the longest (a few minutes).

## Onboarding a customer (a tenant)

1. **Discovery first.** Record the answers (`docs/customers/ACME_RETAIL.md` is the template): currency, limits, roles, approvers, window, masks, what must be auditable.
2. **The customer file.** `genai-assistant-service/policies/customers/<tenant>.yaml`, naming only what differs from `policies/governance.yaml` (see `acme.yaml` and `globex.yaml`). Test it: add the tenant's journeys to `tests/test_customers.py`.
3. **Who may call it.** The people and their roles in the assistant stack's `identity_subject_roles` (Terraform): `"person@customer.example" = ["tenant:<tenant>", "<their role>"]`, then apply the stack.
4. **The backend services.** Each of reconciliation (`RECON_TENANT`), the ledger's accounts and O2C's catalog serves the tenants it is configured for. A new customer on the live cloud needs those configured or made multi-tenant first; the assistant does not do it for them.
5. **Roll out in steps** as the record's rollout plan says, with the way back (lower the limits to zero in the file).

## Promoting the assistant with a canary (GCP-02 Phase C, item 12)

`.github/workflows/promote.yml` ("promote" in Actions) is the way to ship an assistant change that matters: a candidate revision with no traffic and its own tag URL, a 10% canary, the 14-step scenario against the candidate, then 100% and the scenario again. If a gate fails after traffic moved, `rollback` puts the previous revision back at 100% by itself. Inputs: `ref` (branch or tag) and `break` (a drill: ships a deliberately broken candidate to show the rollback; see Drill 6 in `DRILLS.md`). `ops deploy` still goes straight to 100% and skips all of this. To roll back by hand later: `gcloud run services update-traffic genai-assistant-service --region us-central1 --to-revisions <previous revision>=100`.

## What one request costs (GCP-02 Phase C, item 6)

`landscape/measure.py` counts, per agent step, the model calls, tokens and seconds of the scenario's three requests (a question, an explanation, a proposal and its approval) against the stand-ins. With `--compare` each request runs twice, with the intent read by rules first (the default since this change) and with it asked of the model (`GENAI_INTENT_BY_RULES=false`), so the before and after come from the same run. Offline (simulated model) it counts calls exactly; with the live model it gives the real tokens and seconds:

```bash
cd genai-assistant-service
python ../landscape/measure.py --runs 3 --compare --report measure-$(date +%F)-$LLM_MODEL_ID.json     # simulated: no key needed
E2A_PROVIDER_PROFILE=gemini_api python ../landscape/measure.py --runs 3 --compare --pause 10 --report measure-$(date +%F)-$LLM_MODEL_ID.json   # live: 54 model requests
```

The optimisation: a request that names a record and says plainly what it wants ("Why is bank line L-1001 unmatched?", "Propose a write-off for bank line L-1001") is read by the rules, so the IntentAgent makes no model call; an unclear request still goes to the model. Simulated result: 2 model calls become 1 for every request type, and 12 to 23% fewer tokens. The live numbers (29 November 2026) are in `docs/EVALUATION_REPORT.md`: 23 to 30% fewer tokens, one model call fewer on every path, no reliable saving in seconds. Safety is unchanged: the ids are the ones in the text, the policy checks and the second person still apply (`tests/test_intent_by_rules.py`).

## The customer's documents (GCP-02 Phase C, item 9)

A question about rules rather than records ("What is the write-off limit?", "How are short payments handled?", "Who approves an adjustment?") has the intent `POLICY`: the EvidenceAgent searches the customer's synthetic documents instead of the systems of record, and the InvestigatorAgent answers from the passages and cites them (`doc:acme/write-off-policy#limits`). The same grounding as for records applies: a figure the answer states must occur in a cited passage, or the answer falls back to the passages themselves.

- Documents are markdown in `genai-assistant-service/policies/documents/` (shared) and `.../<tenant>/` (that tenant's own; a tenant never sees another's). Each `##` section is one passage. They ship in the image with the policies, so changing a document is a deploy.
- Search is lexical (BM25), with no embeddings, no model and no network: deterministic and enough for a corpus of this size. The `search()` function is the seam where a vector store would go for a large corpus.
- A document that disagrees with the enforced policy would mislead a customer, so `tests/test_documents.py` compares each tenant's document limits, currencies and expiry with `policies/customers/<tenant>.yaml` in CI. Change one and the other fails the build.
- To onboard a customer's documents: add `policies/documents/<tenant>/*.md`, run the tests, deploy with `promote`.
- Live check: the case `policy_answer_comes_from_the_documents` in `landscape/live_trials.py`.

### Log-based metrics for the model's share of the work (GCP-02 Phase B leftover)

The assistant writes one bare JSON line on stdout per answered request (`event: assistant_answer`: status, intent, degraded, intent_by, tokens; never the question or the user). The same `landscape/observability` stack turns them into two log-based metrics: `assistant_answers` (a counter labelled by status, intent, degraded and intent_by) and `assistant_tokens` (a distribution). The first answers "how often did the deterministic fallback replace the model?" (`degraded=true` over all answers); the second "what does a request cost?". Apply with the command above (the new metrics are created; the SLOs stay), then in Monitoring, Metrics explorer, choose `logging.googleapis.com/user/assistant_answers`, group by `degraded`. Metrics only count lines logged after they exist.

## R3 opt-in conversations

Use a single process and synthetic data for this reference implementation. From
`genai-assistant-service/`, run `poetry install -E adaptive` with Python 3.12 and
set `GENAI_ADAPTIVE=true` before application startup. The default model is simulated.
The optional Gemini package can coexist via `-E gemini`. Live performance is unverified.
Keep the existing verified ingress configuration. The conversation endpoints reject
local header-only identity. Use Cloud Run IAM token verification upstream of the
Google identity adapter. Never expose that adapter behind unauthenticated ingress.
For a credential-free exercise run `poetry run pytest -q tests/test_conversations.py`.

1. Send `POST /api/v1/conversations` with JSON `{}` and existing authenticated headers.
   Keep the returned `conversation_id` and `version` (initially 0).
2. Send `POST /api/v1/conversations/{conversation_id}/turns` with a fresh UUID per
   user turn and the last returned version.

   ```json
   {"turn_id":"02463d23-310b-40b6-a36f-397b3cf09675","expected_version":0,"text":"Why is settlement cost higher for bank line L-1001?"}
   ```

3. Try “Was that a surcharge?”, “Focus on that record” and “Propose an adjustment”.
   An unresolved or changed record requires a fresh investigation. Only one proposal
   is tracked per conversation. Review its exact amount and settlement in the
   existing approvals UI or API. A different authorized approver uses the existing
   `POST /api/v1/approvals/{approval_id}/approve` or rejection route.
4. Ask “Status?” and inspect the receipt and physical readback. Approval alone
   does not establish posting. Treat missing confirmation as unresolved.

Only the creating tenant and subject can use the conversation. Each successful HTTP
turn advances the version, including clarification and refusal. A turn that ends with
an error advances it too: send the same `turn_id` and `expected_version` again to get
the new version, and the approval if the turn opened one. A stale, concurrent,
duplicate or 65th turn returns 409. Expiry, restart and inaccessible IDs return 404.
After a lost response, check existing approvals before starting again. Never retry
a financial action to reconstruct history. The store retains opaque turn IDs,
record identifiers with content hashes and workflow references for 30 minutes
from creation, purged on access. No transcript or credentials are retained.
Conversation state remains process-local even with the Firestore approval backend.

To roll back, unset `GENAI_ADAPTIVE` and restart. This drops ephemeral context.
Continue outstanding decisions via existing approval endpoints. Keep approval,
claim and receipt stores intact. The original `/api/v1/ask` remains available.

## R4 durable conversations

Set `GENAI_CONVERSATION_BACKEND=firestore` alongside `GENAI_STATE_BACKEND=firestore`
and the existing adaptive opt-in. Use a dedicated `GENAI_CONVERSATION_COLLECTION`
(default `genai_conversations`) in the configured Firestore database. Configure
a TTL policy on its `ttl` field for physical cleanup. The application enforces the
30-minute expiry independently. The runtime uses document reads, creates and
updates with the existing Firestore client. Memory remains the default and
switching back preserves the Firestore collection.

Every turn runs on E2A's `run_turn()`, with either store. It reserves its UUID before
dispatch and appends verified references after dispatch. Both operations check the
conversation version. A turn whose process stopped stays open and blocks later turns
in that conversation to avoid repeating dispatch. Retry
the same UUID and original expected version to observe the owning user's approval
and receipt when available. An `UNRESOLVED` response means the approval could not
be confirmed. Check the approval system before continuing in a new conversation.
Restart recovery never reruns the first request. The original workflow retains
its business idempotency key and physical ledger confirmation rules.

## C5 logical reconciliation capability

With adaptive conversation already enabled, set `GENAI_EXCEPTION_CAPABILITY`
to `direct` or `specialist` at startup to use the logical reconciliation
exception read. The default `legacy` keeps the previously verified adaptive
read binding. Use E2A v1.27.0, orchestration v0.6.0 and managed providers v0.6.1
as a compatible set. Managed providers remain optional.

The model can request the current exception only. Trusted conversation logic
selects the authorized line and the application builds the ordered bindings.
Both direct and specialist selections use the existing tenant-bound
reconciliation service. The specialist deterministically calls the scoped
exception source and shares the adaptive budget. The evidence returned to the
model contains a closed signal and logical provenance. The service computes
amounts and citations from the verified records. Production dispatch uses a
single attempt because the two bindings share a source. Tests use an offline
MCP stand-in to verify parity and explicitly bounded alternate dispatch.

A denied or failed source leaves the answer unverified. Approvals, material
writes, unknown-effect reconciliation and Firestore state use their existing
paths. To roll back, set `GENAI_EXCEPTION_CAPABILITY=legacy` and restart with
the same state bindings. Preserve recorded evidence, approvals and receipts.
