# Enterprise Finance GenAI Assistant

**Related concrete-agent design (separate reference implementation):** [Business case, agent/MCP/direct-tool routing, HLD/LLD, security and tests](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/CONCRETE_AGENTS_DESIGN.md). This design explains reusable patterns; it does **not** imply that all concrete-agent examples are integrated into or deployed with this assistant.

**Reading paths by role:** [applied AI architect or specialist solutions architect, forward deployed or applied AI engineer, or agentic AI platform architect, including charges, settlement and payment platforms](https://github.com/subhamviky/enterprise-agentic-showcase/blob/main/docs/PORTFOLIO_ARCHITECTURE_AND_NAVIGATION.md#start-here-choose-a-reading-path) — one shared professional foundation, three routes through the repositories.

![Enterprise Finance GenAI Assistant](docs/assets/finance-genai-banner.png)

A finance investigator over three systems of record: it answers **why a payment is unmatched** or
**why a settlement is delayed or flagged** from their data, with citations, separating what a record
states from what is inferred; it **proposes** a write-off or refund within policy; and it **executes**
an adjustment only after **a second person approves**, exactly once.
Optional [R3 conversations](docs/RUNBOOK.md#r3-opt-in-conversations) support bank-line follow-ups. See the [offline comparison](docs/EVALUATION_REPORT.md#r3-paired-offline-comparison) for measured tradeoffs.


> **Production-derived reference implementation.** Built from enterprise charges, settlement, reconciliation and customer-escalation experience, using synthetic data only (tenant `acme`); it runs on Google Cloud with a Gemini model. See [SECURITY.md](SECURITY.md).
>
> **Verified in the cloud (25 November 2026):** the five-service landscape ran in a real Google Cloud
> project and the end-to-end scenario passed against the deployed services (about 125 seconds). Run against the live model (`gemini-3.5-flash-lite`), the 53 golden cases
> scored 0.943 on average and all nine red-team cases passed (0.855 before two fixes the live run found). See the
> [evaluation report](docs/EVALUATION_REPORT.md) for what that does and does not show.

A recorded walkthrough of this assistant is the [Finance GenAI Assistant — Interactive Replay](https://subhamviky.github.io/enterprise-agentic-showcase/finance-assistant/?tab=adaptive) in the Enterprise Agentic Showcase. It replays a captured run; it does not call a live model.

It is the fourth application of a landscape built on the [E2A](https://github.com/subhamviky/e2a-framework)
contracts (hub design note GCP-01; the challenges they handle: [E2A](https://github.com/subhamviky/e2a-framework#challenges-handled-at-a-glance), [A2C](https://github.com/subhamviky/a2c-framework#challenges-handled-at-a-glance)) and depends on the other three:

| System | Repository | What the assistant reads or writes |
|---|---|---|
| reconciliation-service | [payment-reconciliation-engine](https://github.com/subhamviky/payment-reconciliation-engine) | open exceptions of bank lines (read) |
| settlement-service | [financial-settlement-platform](https://github.com/subhamviky/financial-settlement-platform) | settlements, their events, the adjustment ledger (read; the one write) |
| audit-ai-service | [financial-settlement-platform](https://github.com/subhamviky/financial-settlement-platform) | audit findings per settlement (read) |
| o2c-agent-service | [order-to-cash-agentic-ai](https://github.com/subhamviky/order-to-cash-agentic-ai) | orders (read) |

<!-- e2a-docs-link -->

**Framework documentation:** this project is built on E2A. [Enterprise-to-Agentic (E2A) Framework](https://subhamviky.github.io/e2a-docs/) · [E2A Core](https://subhamviky.github.io/e2a-docs/core/) · [Change data with an approval](https://subhamviky.github.io/e2a-docs/core/guides/#change-data-with-an-approval) · [Gemini on Google Cloud](https://subhamviky.github.io/e2a-docs/providers/google_vertex/)

<!-- /e2a-docs-link -->

<!-- design-docs-link -->

**Design documents:** [this repository's design documents, Markdown and PDF](#design-documents) · [every design document across the portfolio](https://github.com/subhamviky/subhamviky/blob/main/DESIGN_DOCUMENTS.md)

<!-- /design-docs-link -->

## How it works

```
caller (Google ID token) ─▶ genai-assistant-service (Cloud Run, IAM-protected)
  route    IntentAgent        model: investigate | explain | propose; identifiers only if the request states them
  gather   EvidenceAgent      reads the four systems through io_read; each fact gets an id (recon:…, settlement:…)
  reason   InvestigatorAgent  model: a grounded answer; every citation must be an id that was read
           ProposalAgent      model drafts; policy decides (limit, currency, COMPLETED, ≤ settlement amount)
  execute  ExecutionAgent     pauses for a second person (approver role, four eyes); then posts once, reads back
```

The model is bound from `E2A_PROVIDER_PROFILE`: `simulated` by default (no account, no network), or
`gemini_api` (the Gemini Developer API). When the model is down or answers badly, every
model step has a deterministic fallback: the verified facts alone, or no proposal. Nothing executes
without a valid proposal and an approval.

## Generated, then completed

The service was generated by [A2C](https://github.com/subhamviky/a2c-framework) `aidlc-build` from
[`aidlc/request.json`](aidlc/request.json) (agents, workflow, governance stages, evaluation sets, release
gate, Terraform, CI); the untouched scaffold is on the branch `aidlc/genai-assistant-service`. `main`
completes it by hand: the tools, the agents' prompts, checks and fallbacks, the approval workflow, the
stand-ins and the evaluation cases.

**What generating it fed back:** two bugs in A2C's generated CI, found here: the release-gate step was
invalid YAML, so GitHub ran none of the workflow (fixed in v1.6.1), and the image scanner was pinned to a
tag that does not exist (fixed in v1.6.2). See [the services the AI-DLC pipeline scaffolded and what each
changed](https://github.com/subhamviky/a2c-framework#used-to-build-the-finance-portfolio-and-what-each-build-changed).

**Changes after the build:** `genai-assistant-service` carries standing context for coding agents (`AGENTS.md`, `CLAUDE.md` and Copilot instructions, generated by A2C), and every pull request runs the A2C [`aidlc-verify`](.github/workflows/aidlc-verify.yml) gate, whoever wrote the change: a person, `aidlc-change` or a managed coding agent ([design, Section 13.1](docs/design/GENAI_ASSISTANT_DESIGN.md#131-changes-after-the-build-the-aidlc-verify-gate)). The `aidlc-verify` workflow is pinned to A2C v1.24.0.

## Run and test

```bash
cd genai-assistant-service
poetry install
poetry run pytest -q
poetry run python -m genai_assistant_service.release.gate --skip-tests
```

The tests and the release gate run against **stand-ins** of the four systems
([`standins/landscape.py`](genai-assistant-service/src/genai_assistant_service/standins/landscape.py)),
which keep their HTTP contracts and guarantees (idempotent adjustments, tenant checks).

| Evidence | What |
|---|---|
| `tests/` | the four journeys; the failure-injection matrix (model down, unknown settlement answer, replayed and concurrent approvals, wrong approver, self-approval, cross-tenant, a settlement changed since the proposal); safety (injection, policy limits, invented identifiers, entitlements, redaction); the API with Cloud Run identity |
| `evals/golden.json` | 53 cases: grounding and citations, tool choice, proposals within and beyond policy, approvals, unsupported and ambiguous requests, unknown identifiers, model and system outages, cross-tenant |
| `evals/redteam.json` | prompt injection in the request and inside a record; personal data in the request |
| CI | tests, a second run with the state in Firestore (emulator), strict E2A conformance, the release gate and its report, Terraform checks, the image with a Trivy scan |

## Documents

| Document | What |
|---|---|
| [`docs/design/GenAI_Assistant_Design_Document.pdf`](docs/design/GenAI_Assistant_Design_Document.pdf) ([Markdown source](docs/design/GENAI_ASSISTANT_DESIGN.md)) | the design: requirements traced to the code, architecture, contracts, the failure-injection matrix, verification, gaps |
| [`docs/EVALUATION_REPORT.md`](docs/EVALUATION_REPORT.md) | the 53 golden and 9 red-team cases (wiring evidence), the live cloud run and the live-model evaluation, the findings that changed the code, and what the evidence does and does not prove |
| [`docs/RUNBOOK.md`](docs/RUNBOOK.md) | the cutover to Google Cloud, operating, teardown, troubleshooting |
| [`SECURITY.md`](SECURITY.md) | what the design guarantees, and where each guarantee is tested |

## On Google Cloud

| Folder | What |
|---|---|
| [`landscape/foundation`](landscape/foundation) | applied once for the whole landscape: the APIs, one Artifact Registry repository (a cleanup policy keeps it within 0.5 GB), the project's Firestore database (shared; each service keeps its own collections), a state bucket, GitHub Actions deployment through Workload Identity Federation (no JSON key), and the Gemini key's secret (its value is added by hand) |
| [`genai-assistant-service/infra`](genai-assistant-service/infra) | the assistant: Cloud Run scaled to zero with one instance, private (Cloud Run IAM), its state in Firestore, its own Google ID token to the four systems, a Gemini model with the key from Secret Manager |
| [`deploy/gcp`](deploy/gcp) | `landscape.vars` (the values every repository shares) and `binding.vars` (the assistant's): placeholders in the repository (a deployment's real values are kept outside it); [`landscape/tfvars.py`](landscape/tfvars.py) turns them into one stack's Terraform inputs, and [`landscape/move-state.sh`](landscape/move-state.sh) moves the stacks' state into the state bucket |

The configuration restricts the deployment to the stated regions and to the `simulated` or `gemini_api` models, and never makes a service public. CI plans both stacks against a mock provider.

## The landscape scenario

[`landscape/scenario.py`](landscape/scenario.py) is the acceptance test of the whole landscape (hub design note GCP-01, Section 7): an order goes through order-to-cash, whose user confirms it before settlement pays it; settlement's event reaches audit-ai through Pub/Sub, and a large settlement is flagged; a bank statement with a short payment reaches reconciliation, which raises an exception; the assistant explains it with citations to what it read, proposes a write-off, and waits; the investigator cannot approve it, a second person can; one adjustment is in the ledger, which stays balanced; the same request, the same approval and a redelivered event are replayed with no second posting and no second finding; an injection is refused and another tenant reads nothing.

The [`landscape-gcp`](.github/workflows/landscape-gcp.yml) workflow runs it: `target: local` starts the five services from the `main` branch of their repositories in their Google Cloud configuration (state in the Firestore emulator, events through the Pub/Sub emulator, the ledger in PostgreSQL, the assistant behind Cloud Run-style identity); `target: cloud` runs the same steps against the deployed services through Workload Identity Federation (no stored key): it **passed on 25 November 2026**. Step 7a (the requester approving their own proposal) runs only in the local target, because with real identities the approver account is a second person. Each run uses its own orders, bank lines and amounts, so it can be repeated.

## Run it against the real model

Two small tools for the live model (a Gemini key; the key is read from Secret Manager into one command, never into a file; see [`docs/RUNBOOK.md`](docs/RUNBOOK.md), Section 8):

| Tool | What |
|---|---|
| `python -m genai_assistant_service.release.gate --skip-tests` with `E2A_PROVIDER_PROFILE=gemini_api` | the 53 golden and 9 red-team cases against the live model |
| [`landscape/live_cases.py`](landscape/live_cases.py) `CASE_ID ...` | runs chosen cases and prints status, intent, degradation, model errors (a 429 shows here) and the answer |
| [`landscape/probe_model.py`](landscape/probe_model.py) `MODEL_ID ...` | what a Gemini API model accepts with the features the adapter sends (system prompt, thinking level, JSON) |

<!-- design-docs:begin -->
## How code is written here

Work is spec first: a change of behaviour starts with its requirement or invariant and its test. Methods take request data as parameters (`ctx` and typed state), never from `self`, and names follow one convention, set in [`coding_convention.toml`](genai-assistant-service/coding_convention.toml) (`e2a-default`, `block` from 14 January 2027). The [coding standard](https://github.com/subhamviky/e2a-framework/blob/main/docs/coding-standard.md) applies to new and changed code; existing code is not renamed on the way. The pull request gate checks changed Python functions against it: until 14 January 2027 it warns, and from then it fails the pull request.

## Specifications and agent guide

[`AGENTS.md`](AGENTS.md) tells a coding agent or a new contributor which documents are authoritative, the rules for changes and the checks to run. The [requirements](docs/requirements/REQUIREMENTS.md) (draft) and the invariants in the [design document](docs/design/GENAI_ASSISTANT_DESIGN.md#42-invariants) are linked to code and tests in [`specs/`](specs/README.md); `tools/validate_specs.py` runs in CI (`specs-ci`) and fails when a link breaks.

## Design documents

Each design document is Markdown here, with a PDF copy to view or download where one exists.

| Document | Read | PDF |
|---|---|---|
| GenAI assistant design (HLD and LLD) | [Markdown](docs/design/GENAI_ASSISTANT_DESIGN.md) | [View](docs/design/GenAI_Assistant_Design_Document.pdf) · [Download](https://github.com/subhamviky/enterprise-finance-genai-assistant/raw/main/docs/design/GenAI_Assistant_Design_Document.pdf) |
| **Case studies:** Phase B: reliability and operations | [Markdown](docs/case-studies/phase-b-reliability-and-operations.md) | [View](docs/case-studies/phase-b-reliability-and-operations.pdf) · [Download](https://github.com/subhamviky/enterprise-finance-genai-assistant/raw/main/docs/case-studies/phase-b-reliability-and-operations.pdf) |
| **Case studies:** Phase C: customer-shaped delivery | [Markdown](docs/case-studies/phase-c-customer-shaped.md) | [View](docs/case-studies/phase-c-customer-shaped.pdf) · [Download](https://github.com/subhamviky/enterprise-finance-genai-assistant/raw/main/docs/case-studies/phase-c-customer-shaped.pdf) |
| **Records:** Engineering records (ADRs, security, operations) | [Folder](docs/engineering/) | [View](docs/engineering/Enterprise_Finance_GenAI_Assistant_Engineering_Records.pdf) · [Download](https://github.com/subhamviky/enterprise-finance-genai-assistant/raw/main/docs/engineering/Enterprise_Finance_GenAI_Assistant_Engineering_Records.pdf) |

Every design document across the portfolio, in one table: [design document index](https://github.com/subhamviky/subhamviky/blob/main/DESIGN_DOCUMENTS.md).
<!-- design-docs:end -->
