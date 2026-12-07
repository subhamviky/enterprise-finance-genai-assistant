# Data classification and handling

- **Status:** Author-reviewed reference design · **Owner acceptance:** 7 December 2026 · **Applies to:** the whole landscape (assistant, settlement, audit-ai, reconciliation, O2C).
- **Accepted residual risk:** Paused approvals retain query and checkpoint data. Masking is field-specific and provider retention has not been verified.

## Rule

**All data is synthetic.** No real customer, payment, account, person or document may be put into this landscape ([SECURITY.md](../../../SECURITY.md), [ADR 0002](../adr/0002-synthetic-data-only.md)). This inventory describes the synthetic reference design. Real-data adoption requires the separate controls and decisions below.

## Data inventory

| Data | Where it lives | Classification if it were real | Retention here | Protection |
|---|---|---|---|---|
| Orders, customers, amounts, currencies | O2C state (Firestore) | Confidential | until teardown | private Cloud Run, tenant-scoped keys |
| Settlements and the ledger | PostgreSQL on a VM (no external address) | Restricted (financial) | until teardown; daily `pg_dump` with a 14-day bucket lifecycle rule; scratch restore demonstrated | VM account can create backups only; IAP for operators; secrets in Secret Manager |
| Bank lines, payer account references, open items | reconciliation state (Firestore) | Restricted | until teardown | private; one tenant per deployment |
| Audit findings (risk, rule hits) | audit-ai state (Firestore) | Confidential | until teardown | private; Pub/Sub push with signed tokens |
| Approvals, proposals, receipts, idempotency claims | assistant state (Firestore) | Confidential | until teardown (pending approvals expire lazily after the configured 24 h or 48 h decision window; records stay) | tenant-scoped keys, compare-and-set |
| Assistant query and retrieved evidence | request/workflow state, approval records and checkpoints for paused proposals, and model prompts on model-backed paths | Confidential | persisted approval state has no documented purge before teardown; provider retention depends on the plan and terms | pattern masking on the query; the per-answer metric omits query text and user identity |
| Terraform state | local working directories and, after migration, the state bucket | Restricted | versioned bucket with lifecycle cleanup; local copies may remain | restricted bucket access; exclude state and backend files from published evidence |
| Policy documents of a customer | files in the image | Internal | with the image | tenant scope enforced in search |
| Logs | Cloud Logging | Internal | no custom retention configured in these stacks | request events can contain paths and caller-supplied correlation IDs; the answer metric includes tenant and correlation IDs, status and counts |
| Gemini API key | Secret Manager | Secret | until teardown | value supplied out of band; Cloud Run receives it through a Secret Manager reference |

## Handling rules

1. **Masking.** The query firewall and answer-text redaction use patterns for IBANs, payment-card numbers and e-mail addresses. Globex configures additional US phone and bank-account patterns. Tenant stages run during the workflow. The final answer formatter also redacts text outside the tenant context on the ask path, so this second pass uses the base policy. This is field-specific masking. Model prompts can also include retrieved evidence, and approval views and structured response fields need separate review.
2. **Model provider.** Requests to the model provider may be retained or used by the provider depending on its terms. This is acceptable only because the data is synthetic; a real deployment needs a provider and a plan with contractual no-training terms and a data-processing agreement.
3. **Identity.** Cloud identity uses account e-mail addresses and role grants. Approval records retain requester and decider identifiers. The assistant-answer metric omits user identity. Evidence publication and third-party data flows require their own checks.
4. **Deletion.** The planned teardown includes the Firestore database, backup bucket, Secret Manager secrets and WIF resources. Verify deletions and handle retained copies and the independent provider key separately ([teardown](../operations/teardown-and-exit.md)).
5. **Evidence.** Review screenshots and logs for identifiers and secrets before publishing. The captures are available under [cloud evidence](../../EVIDENCE.md). A completed per-artifact sign-off is not recorded.

## If this ever carried real data

Out of scope here; the minimum would be: classification sign-off, a lawful basis and a records-of-processing entry, a provider contract, a retention schedule, field-level encryption for account numbers, a data-subject-request path, and a security review (see the [threat model](threat-model.md)).

## Evidence

- The [approval store](../../../genai-assistant-service/src/genai_assistant_service/services/stores.py) persists the query, proposal and checkpoint. The [state binding](../../../genai-assistant-service/src/genai_assistant_service/services/state.py) selects local or Firestore state. See the [expiry decision](../adr/0014-approvals-expire-lazily-with-compare-set.md) and the [redeploy drill](../../DRILL_RESULTS.md#drill-4-redeploy-the-assistant-while-an-approval-waits).
- The [governance stages](../../../genai-assistant-service/src/genai_assistant_service/services/governance.py), [default policy](../../../genai-assistant-service/policies/governance.yaml), [Globex overrides](../../../genai-assistant-service/policies/customers/globex.yaml) and [assistant formatting and logging](../../../genai-assistant-service/src/genai_assistant_service/services/assistant.py) define the masking and metric fields. The [investigator prompt](../../../genai-assistant-service/src/genai_assistant_service/agents/investigator_agent.py) includes retrieved evidence. [Document tests](../../../genai-assistant-service/tests/test_documents.py) exercise tenant-scoped lookup.
- The [foundation stack](../../../landscape/foundation/main.tf) declares Firestore, the Terraform state bucket and the provider secret. The [assistant stack](../../../genai-assistant-service/infra/main.tf) references the secret. See [backup and restore evidence](../../DRILL_RESULTS.md#drill-3-restore-of-the-ledger-backup) for the scratch restore and VM download denial.
