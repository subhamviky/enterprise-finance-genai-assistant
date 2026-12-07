# Threat model: the assistant and its landscape

- **Status:** Author-reviewed reference design · **Owner acceptance:** 7 December 2026 · **Method:** STRIDE per trust boundary, plus the LLM-specific threats (OWASP Top 10 for LLM applications) · **Scope:** `genai-assistant-service` and how it reaches the four systems (settlement, reconciliation, audit-ai, O2C) on Google Cloud. Reference implementation on synthetic data: see [data classification](data-classification.md).
- **Accepted residual risk:** The deployer has broad permissions. Live multi-tenant ledger isolation and broader indirect-injection resistance remain unverified.

## 1. What we protect (assets)

| Asset | Why it matters |
|---|---|
| The ledger (settlement-service's PostgreSQL) | money records; a wrong posting is the worst outcome |
| The approval record and the idempotency claim | they decide whether an adjustment is posted, and once |
| Tenant separation | one customer must never read or approve another's records |
| The Gemini API key and the service identities | abuse consumes the model's rate limit and could impersonate a person |
| The audit trail (correlation id, receipts, audit-ai findings) | accountability |

## 2. Trust boundaries and actors

```
 person / scenario account ──(Google ID token)──▶ [Cloud Run IAM] ──▶ genai-assistant-service
                                                                         │ (service ID token, per call)
          Gemini API (external, key from Secret Manager) ◀───────────────┤
          Firestore (state) ◀────────────────────────────────────────────┤
          settlement / reconciliation / audit-ai / O2C (private Cloud Run) ◀┘
 GitHub Actions ──(Workload Identity Federation)──▶ deployer SA ──▶ Cloud Run, Artifact Registry, Terraform-managed resources
```

Actors: an investigator, an approver, an operator (the owner), a hostile caller (authenticated or not), a hostile or confused model, hostile content inside a record or document, a hostile payer who controls a bank-line reference, a compromised database host.

## 3. Threats and controls

| # | Threat (STRIDE) | Where | Control | Evidence |
|---|---|---|---|---|
| T1 | **Spoofing**: calling as someone else | ingress | the reference deployment config uses private Cloud Run invoker grants; Cloud Run IAM verifies the Google ID token; the caller selects a tenant and optionally an acting role, both checked against deployment grants (401/403 on failed identity or authorization). Stand-ins use local headers | [routers/identity.py](../../../genai-assistant-service/src/genai_assistant_service/routers/identity.py), [tests/test_api.py](../../../genai-assistant-service/tests/test_api.py) |
| T2 | **Spoofing**: a service calls another as itself | service to service | the assistant uses its workload identity for downstream HTTP calls on the Cloud Run binding; each callee requires an invoker grant | [assistant Terraform](../../../genai-assistant-service/infra/main.tf), [deployment bindings](../../../deploy/gcp/binding.vars) and [runbook](../../RUNBOOK.md#6-the-services-in-this-order) |
| T3 | **Tampering**: a model drafts an unauthorised adjustment (prompt injection) | proposal | the model cannot post; policy checks (limits, currency, settlement in evidence and COMPLETED, exact gap, not ambiguous) run in code; the tenant policy requires one or more distinct authorized approvers, separate from the requester; posting is idempotent and read back | [tests/test_adversarial.py](../../../genai-assistant-service/tests/test_adversarial.py), [tests/test_failure_matrix.py](../../../genai-assistant-service/tests/test_failure_matrix.py), [ADR 0007](../adr/0007-model-never-moves-money-policy-checks-plus.md) |
| T4 | **Tampering**: injection in the request | firewall | patterns tolerant of spacing and filler, length limit; the firewall is the first line, never the only control | [post-incident review 0010](../postmortems/0010-firewall-pattern-gap.md) |
| T5 | **Tampering**: injection inside a record or document | evidence | retrieved text is evidence, not instruction: the prompt says so, answers must cite what was read, figures must occur in it; the agent's tools are an allow-list; tests plant instructions in a record and a document | [test_adversarial.py](../../../genai-assistant-service/tests/test_adversarial.py), [test_documents.py](../../../genai-assistant-service/tests/test_documents.py) |
| T6 | **Tampering**: a path or query smuggled in an identifier | tools | tool arguments are validated (no `/ ? # % \` and a length cap); model-extracted intent identifiers must occur in the query; downstream tool inputs have separate validation | [tools/catalog.py](../../../genai-assistant-service/src/genai_assistant_service/tools/catalog.py), adversarial tests |
| T7 | **Repudiation**: "I did not approve that" | approval | the approval records requester and approver(s) and posting receipts include approval identity fields where applicable; HTTP request metadata includes a correlation ID; the answer metric is a separate event | [ApprovalStore](../../../genai-assistant-service/src/genai_assistant_service/services/stores.py), [ADR 0016](../adr/0016-correlation-id-every-call-one-json-log-line.md) |
| T8 | **Information disclosure**: cross-tenant read | state, tools, documents | assistant state access and document search use tenant scope; 24-tenant stand-in coverage and document-scope tests | [tests/test_isolation.py](../../../genai-assistant-service/tests/test_isolation.py), [test_documents.py](../../../genai-assistant-service/tests/test_documents.py) |
| T9 | **Information disclosure**: personal data in answers or logs | output, logs | pattern masking covers query and answer-text fields at governance stages; tenant overrides and final response handling are described in [data classification](data-classification.md); the metric line holds no question text and no user | [governance redaction](../../../genai-assistant-service/src/genai_assistant_service/services/governance.py), [ADR 0022](../adr/0022-log-based-metrics-from-one-json-line-per.md) |
| T10 | **Information disclosure**: secrets | repo, images | cloud workflows authenticate with short-lived WIF credentials; the Gemini key is a Secret Manager secret; the runtime image has no `pip`; A2C CI fails on fixable high/critical image findings and gates its own deploy job. The separate `ops` and `promote` workflows have their own steps | [A2C CI](../../../.github/workflows/genai-assistant-service-a2c-ci.yml), [ADR 0005](../adr/0005-github-actions-authenticates-google-cloud.md), [ADR 0020](../adr/0020-remove-pip-from-runtime-image.md) |
| T11 | **Denial of service**: one tenant fills capacity | assistant | per-instance tenant admission on ask and workflow resume; over-limit gets a retryable 503 | [ADR 0012](../adr/0012-per-tenant-flight-share-per-instance.md) |
| T12 | **Denial of service**: rate-limit exhaustion on the model | model | configured model timeout/retry and bridge bounds; degrade to verified facts or a safe non-action where applicable; live-trial harness stops on 429 | [ADR 0006](../adr/0006-gemini-through-e2a-managed-providers-with.md) |
| T13 | **Elevation of privilege**: a role acts as approver, or the requester approves their own | approval | the decider must hold the customer's approver role and differ from the requester; several approvers must be distinct | [_authorize_decision](../../../genai-assistant-service/src/genai_assistant_service/workflow/investigation_workflow.py), [test_customers.py](../../../genai-assistant-service/tests/test_customers.py) |
| T14 | **Elevation of privilege**: a compromised database host reads or deletes backups | backups | the VM's account can create backup objects only; restoring is an operator act | [post-incident review 0007](../postmortems/0007-first-backup-restore-failed.md) |
| T15 | **Elevation of privilege**: abuse of the deployer | CI | provider checks the owner and deployer impersonation is granted to an explicit repository list; no Logs Viewer role is assigned by the foundation. Removal is part of the teardown plan | [ADR 0005](../adr/0005-github-actions-authenticates-google-cloud.md) |
| T16 | **LLM**: excessive agency | agents | per-agent tool allow-lists and entitlements; the only material tool is the execution agent's, after approval | [policies/governance.yaml](../../../genai-assistant-service/policies/governance.yaml) |
| T17 | **LLM**: overreliance on a wrong answer | answers | grounding rule; `verified` versus `inferred`; the deterministic fallback states facts only | [ADR 0009](../adr/0009-grounded-answers-citations-must-be-records.md) |

## 4. Residual risks and what is not covered

- **Model behaviour is not guaranteed.** Deterministic checks gate posting. Model output can degrade, mislead within the evidence, or omit relevant facts. See the [evaluation record](../../EVALUATION_REPORT.md).
- **Indirect injection is tested with planted strings, not with a corpus of real attacks.** The suite grows with findings.
- **The deployer is over-privileged for a demo** (run.admin, datastore.owner, storage.admin, compute.admin, pubsub.admin, secretmanager.admin and others). Acceptable for a short-lived synthetic project; not for production.
- **One tenant per deployment for the other four services** ([ADR 0013](../adr/0013-other-services-serve-one-tenant-per-deployment.md)): assistant isolation is exercised in CI with stand-ins; the live scenario checks a denied tenant, with no multi-tenant live ledger result.
- **No penetration test, no WAF, no DDoS protection beyond Cloud Run's defaults;** the reference configuration uses private invoker grants; deployed IAM drift is outside this audit.
- **Supply chain:** dependencies are pinned and the image is scanned, but there is no SBOM-based policy gate and no signature verification of base images.

## 5. Review

The [assistant CI](../../../.github/workflows/genai-assistant-service-ci.yml) runs the service tests with stand-ins and includes a Firestore emulator job. [Recorded cloud runs](../../DRILL_RESULTS.md) cover selected denial and replay paths, a redeploy with an open approval, and the ledger backup read refusal. Managed IAM, multi-tenant live ledger isolation, resistance to broad indirect-injection variants and production-grade audit retention require separate validation.

Revisit when a service becomes public, real data is introduced, a second customer runs on the live cloud, or a new tool with write access is added.
