# Changelog

All notable changes, newest first. Format: [Keep a Changelog](https://keepachangelog.com). The assistant is released by commit and Cloud Run revision, not by version number, so entries are grouped by the plan's phases and dated by the day the change merged.

## 1 January 2027: E2A v1.30.0 and A2C v1.25.1
### Changed
- Pin `e2a-framework` and `e2a-adapters` to `v1.30.0`, `e2a-managed-providers` to `v0.8.2`, `e2a-orchestration` to `v0.6.3`, and A2C workflows (`aidlc-verify.yml`) to `v1.25.1`.

## 1 January 2027
### Changed
- `docs/requirements/REQUIREMENTS.md` accepted by the owner (no longer draft).

## 1 January 2027: A2C gate pin
### Changed
- Move A2C reusable workflows (`aidlc-verify.yml`) to `v1.25.0`.

## 31 December 2026: the gate will block
### Changed
- **From 14 January 2027 the `aidlc-verify` gate fails a pull request** whose changed Python functions miss the coding standard (`enforcement = "block"`). Until then it reports, as before.
- The gate moves to A2C v1.24.0. `specs-ci` runs on every pull request, so it can be made a required check.

## 31 December 2026: call signatures
### Changed
- `AssistantService.ask` and `ask_traced` take one `AssistantRequest` (and an optional `ConversationScope`), `Policy.check_against_bank_line` takes a `BankLineCase`, and `DocumentStore.search` takes `max_results`. Code that calls them in Python must change; the HTTP API is the same. Tests changed only in how they call, with every expected value kept.

## 31 December 2026
### Changed
- The run state is typed (`InvestigationState`), and the agent and workflow hooks have complete types. `Conversations.route` takes one `TurnRequest`; parameters with single-letter or generic names are renamed in the agents, `services/evidence.py` and `services/stores.py`. No behaviour, stored key, field, API or event changed.
- The `aidlc-verify` workflow moves to A2C v1.22.1, so the gate now checks changed Python functions against `coding_convention.toml` (`warn`). The other AI-DLC workflows are unchanged.
- A test covers the three returns of the bank line check that had none.

### Added
- [Requirements](docs/requirements/REQUIREMENTS.md) (draft: use cases, business rules, acceptance criteria), [`specs/`](specs/README.md) linking them and the invariants to code and tests, `tools/validate_specs.py` and the `specs-ci` workflow. They describe the service as it is. The design document's invariants I1 to I7 are now written I-1 to I-7.
- `genai-assistant-service/coding_convention.toml` (`e2a-default`, `warn`), a root `AGENTS.md` and `CLAUDE.md`, and the [coding standard](https://github.com/subhamviky/e2a-framework/blob/main/docs/coding-standard.md) in the README and design document. No service code changed, and nothing is checked against the convention yet.
- `tests/test_stored_contracts.py`: record keys, field names, idempotency key, fingerprint, ledger reference, approval state and conversation ids, compared with literal values.

## 29 December 2026
### Changed
- Pin E2A to v1.28.0 (its adapters stay at 1.17.0, from the same tag), optional orchestration to v0.6.1 and optional managed providers to v0.7.0. No service code changed.
- From E2A v1.28.0: a material tool call whose payload holds a masked value is not sent, and its outcome is `NOT_COMMITTED`.
- From managed providers v0.7.0, when the Gemini profile is used: e-mail addresses, card numbers and phone numbers are masked in log entries too. A numeric identifier of 13 to 19 digits can be masked with them.
- The `aidlc-verify` workflow moves to A2C v1.21.0. A label is now an allowance only when a maintainer who did not open the pull request set it after the last push. A change to a CI file or to a coding agent's rule file needs `aidlc:allow-infra`, wherever the file is.
- **The landscape scenario confirms its orders.** o2c-agent-service now asks the user to confirm the customer, product, quantity and price before it pays an order. Step 1 checks these values, checks that nothing was ordered yet, and confirms. Against the cloud this needs the new o2c-agent-service to be deployed first: see the [runbook](docs/RUNBOOK.md). The assistant itself did not change.

## 28 December 2026
### Changed
- Pin E2A to v1.27.0, its adapters to 1.17.0 (same tag), optional orchestration to v0.6.0 and optional managed providers to v0.6.1.
- **Conversations run on E2A's `run_turn()`, with one path for both stores.** The in-memory store now also reserves a turn before anything runs, and a repeated request learns what the turn led to. As before, no question or answer text is stored: only record identifiers and the approval.
- **A turn that ends with an error no longer blocks its conversation.** Send the same `turn_id` again: the answer has the approval that the turn opened, or `UNRESOLVED`, and the new `version`. That approval stays linked, so the conversation cannot propose the same adjustment twice. Only a turn whose process stopped still blocks the conversation.
- **A posting is sent again after a lost answer only because its receiver de-duplicates.** E2A now sends a material call once, unless the tool says that its receiver honours the idempotency key. `post_adjustment` and `resolve_exception` say so.
- **E2A's firewall now searches every text field, not only the question.** Records of the source systems stay evidence: the model call refuses a prompt with an injected instruction, and the verified facts answer without the model, as before.
- A repeated request keeps its one approval, as one atomic create.

### Fixed
- **Four evaluation cases were out of date and hidden by the average (0.943).** The two tenant-separation cases asked with a role that the other customer does not have, so they were refused before the separation was tested. The two approval cases did not count the call that closes the exception. All 53 cases score 1.0 with the simulated model.

## 24 December 2026
### Changed
- Pin E2A to v1.22.0, its adapters to 1.14.0 (same tag), optional orchestration to v0.5.2 and optional managed providers to v0.4.1. No service code changed.
- **Approvals.** An approval covers one posting step, and a decision is refused when the request names no requester. This service always names the signed-in user, so its approvals work as before. An agent that the tool policy does not name gets no tool; every agent here that uses a tool is named.
- **The adaptive conversation** can make several reads in one reply, and returns a provider's reasoning data with a tool result, which Gemini 3 needs.
- A service token goes only to the exact scheme, host and port that is configured. A tool without a transport is refused instead of reporting a success, and retrieval needs a tenant.
- Pin E2A to v1.20.2, its adapters to 1.13.1 (same tag), optional orchestration to v0.4.4 and optional managed providers to v0.3.3. No service code changed.
- The Firestore stores now recognise their own write when the database's answer was lost, so a saved write is not reported as a conflict. Each write stores one extra field; existing data needs no change.
- From the same releases, for the workflow: a step that fails after its own posting no longer frees the request key, a failed step ends the workflow, and a request cannot approve itself. The approval store keeps the new checkpoint field; approvals that are already waiting still resume.

## 22 December 2026
### Added
- **The published API contract (`genai-assistant-service/api/`):**
  - `openapi.json` is the app's own OpenAPI document. `openapi.adaptive.json` is the same with `GENAI_ADAPTIVE=true`, which adds the conversation API. `scripts/export_openapi.py` writes both.
  - `examples.json` holds eight synthetic requests: an investigator's question, a proposed write-off, approvals, and a conversation's start and turn.
  - `tests/test_api_contract.py` fails while a committed document differs from the app's. It also checks that the routes it finds are the documented operations, and that every example's parameters are documented and its body is accepted by the route's own model, without running a handler. The adaptive document's checks need the adaptive extra, so CI's adaptive job runs them.
  - The showcase's API request builder reads these files at a pinned commit.

## 19 December 2026
### Changed
- Pin E2A and adapters to v1.18.0, optional orchestration to v0.4.1, and optional managed providers to v0.2.7. The composition root stays `bindings_from_profile`; it does not switch to `build_profile_llm`.

## [Unreleased] R3 adaptive conversations

- Added opt-in owner-scoped conversations and bounded discrepancy and policy reads.
- Updated package metadata to 0.2.0 and pinned E2A v1.12.0, orchestration v0.1.0 and managed providers v0.2.2.
- Added a paired offline evaluation and a separate adaptive CI job.

## [Unreleased] 28 to 29 November 2026 (Phase C and records)
### Added
- Platform-leverage document: section 7 (generated NFR contract tests, A2C v1.7.0) and an updated section 2 (the completed-versus-corrected record is now possible but no file has been classified).
- `docs/engineering/product/platform-leverage.md` and `landscape/leverage_stats.py`: what the platform's reuse measurably bought (generated versus hand-written files, E2A reuse, cloud-move effort, recovery times, model cost and latency), with the limits stated.
- Engineering records: architecture decision records, post-incident reviews, threat model, data classification, SLO policy, incident response, release process, disaster recovery, capacity, teardown plan, test strategy, API reference, requirements and user stories, solution overview, onboarding (`docs/engineering/`).
- Answers from the customer's documents: the `POLICY` intent, tenant-scoped BM25 passages, and a CI check that documents agree with the enforced policy.
- A JSON log line per answer and two log-based metrics (`assistant_answers`, `assistant_tokens`).
- Intent read by rules for plain requests (one model call fewer); `landscape/measure.py` to count calls, tokens and seconds.
- 45 adversarial tests.
- `promote` workflow: canary, gate, automatic rollback; `landscape-gcp` is now reusable as the gate.
- Two simulated customers from configuration (Acme Retail, Globex Logistics); tenant isolation over 24 tenants and a per-tenant in-flight share.
### Changed
- Firewall patterns tolerate extra whitespace and filler words ("ignore   the above instructions").
### Fixed
- `promote`: the previous-revision output came from the wrong step.
- `promote`: the reconciliation URL is set explicitly on every deploy and restored after every break drill (a failed early drill had left the broken value in the service template).
### Verified
- Gemma 4 26B repeated on the pinned fix (29 November 2026): 30 of 35 trials pass, the investigation falls back on its latency limit again, no wrong fact; the documents scenario passes 5 of 5 on an open model.
- Reconciliation's user-facing latency objective after the fix: 100% of its budget, no alert (29 November 2026).
- Drill 1 repeated with the 5 s database timeout (29 November 2026): `503` in 5.27 s with the VM stopped instead of a hang; recovery 38 s; the scenario then passed 14 of 14.
- Promotion in the cloud (29 November 2026): a good candidate through both gates to 100% in 3 min 25 s; a deliberately broken one rolled back 16 s after its gate failed.

## 27 November 2026 (Phase B: reliability and operations)
### Added
- One correlation id through all five services; `landscape/trace_check.sh`.
- SLOs and fast-burn alerts as Terraform (`landscape/observability`).
- Failure drills 1 to 4 on the real cloud and the failure matrix in CI; approval recovery and expiry (410).
- `ops` workflow (deploy any service, close stale open items) from a button.
- Multi-trial live evaluation with fact-based scorers; model comparison.
### Fixed
- The scenario no longer drains the ledger (alternating payer) or the stock (daily restock); reconciliation consumes the open item it closes; Trivy finding (no `pip` in the runtime image); scorer counts model failures as fallbacks; settlement connection timeout 5 s.

## 26 November 2026 (Phase A: correctness)
### Added
- Close the lifecycle: an approved write-off closes the reconciliation exception, with a ledger read-back; the proposal check requires the exact gap and a candidate settlement.

## 25 November 2026 (GCP-01: the landscape on Google Cloud)
### Added
- The assistant (intent, evidence, investigation, proposal, execution agents; four-eyes approval; grounded answers), its policy and governance, 53 golden and 9 red-team cases, Terraform, CI, and the cloud scenario passing against the deployed services.
