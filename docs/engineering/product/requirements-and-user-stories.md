# Requirements and user stories

- **Status:** Draft 2026-11-28, awaiting owner review · The design document (`docs/design/GENAI_ASSISTANT_DESIGN.md`, section 2) traces requirements to the design; this document states them from the users' side, with acceptance criteria that are tests.

## Personas

| Persona | Goal |
|---|---|
| **Investigator (Ana)** | understand why a payment is unmatched or a settlement delayed, and get a safe proposal to fix it |
| **Approver (Bo)** | decide a proposed adjustment quickly, knowing what it is and that nothing was posted yet |
| **Customer administrator** | have the assistant follow the customer's limits, currencies, roles and documents |
| **Operator** | ship changes safely, see when the model is not doing the work, recover from failures |
| **Auditor** | reconstruct who asked, who approved, what was posted and why |

## Stories and acceptance criteria

The criteria and their tests are stated in the [requirements](../../requirements/REQUIREMENTS.md#4-acceptance-criteria). U14 and U17 are shown by drills and have no criterion with a test.

| # | As a... | I want... | So that... | Acceptance criteria |
|---|---|---|---|---|
| U1 | investigator | to ask why bank line L-1001 is unmatched | I find the cause without opening four systems | AC-1 |
| U2 | investigator | to ask why a settlement was flagged or an order was not paid | I see verified facts separately from the assistant's reasoning | AC-2 |
| U3 | investigator | to ask for a write-off or refund on a line | the fix is prepared for me | AC-3 |
| U4 | investigator | to be told when a request exceeds the limit | I do not wait for an approval that cannot happen | AC-4 |
| U5 | approver | to approve a proposal made by someone else | no one approves their own money movement | AC-5 |
| U6 | approver | the posting to happen exactly once, even if I click twice | the ledger stays right | AC-6 |
| U7 | approver | an unanswered proposal to lapse | stale proposals cannot be posted later | AC-7 |
| U8 | investigator | the exception to close after the posting | I do not do it by hand | AC-8 |
| U9 | customer administrator | limits, currencies, approver roles, number of approvers and the decision window from a file | onboarding a customer is configuration | AC-9 |
| U10 | customer administrator | questions about our rules answered from our documents | people get the policy right, with a citation | AC-10 |
| U11 | customer administrator | no customer to see another's data or crowd it out | I can trust the service | AC-11 |
| U12 | investigator | personal data masked in answers | I do not copy an IBAN into a ticket | AC-12 |
| U13 | operator | a deliberately hostile request to cause no action | the assistant cannot be talked into posting | AC-13 |
| U14 | operator | a bad release to be undone automatically | a mistake does not reach every user | a failed gate restores the previous revision (Drill 6) |
| U15 | operator | to see when the model is not doing the work | I know when quality has dropped | AC-17 |
| U16 | auditor | to follow one request through all services | I can reconstruct what happened | AC-17 |
| U17 | operator | recovery from a stopped ledger, a stalled feed, a lost backup and a mid-approval redeploy | outages are boring | the four drills' recorded recoveries (`docs/DRILL_RESULTS.md`) |

## Non-functional requirements

| Area | Requirement | Where |
|---|---|---|
| Capacity | one instance per service; per-tenant in-flight share; model calls bounded | [capacity](../operations/capacity.md) |
| Availability | 99% non-5xx per service over 28 days; the model is optional (the system degrades to facts) | [SLO policy](../operations/slo-and-error-budget.md) |
| Security | private services, verified identity, no keys, least-privilege tools | [threat model](../security/threat-model.md) |
| Data | synthetic only | [data classification](../security/data-classification.md) |
| Auditability | who asked, who approved, what posted, one id across services | design section 10, ADR 0016 |
| Operability | button-driven deploy and promote; runbook; drills | [release process](../operations/release-process.md) |

## Out of scope

Real customer data, a user interface, multiple regions, real-time streaming, other currencies than those a customer allows, automatic approval of any adjustment.
