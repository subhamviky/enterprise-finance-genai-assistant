# Enterprise Finance GenAI Assistant — Requirements

**Repository:** `enterprise-finance-genai-assistant` · **Service:** `genai-assistant-service`

> **Status:** Accepted by owner (1 January 2027).
>
> **Authority.** This document states the use cases (UC), business rules (BR) and acceptance criteria (AC). It was written on 31 December 2026 from the [design document](../design/GENAI_ASSISTANT_DESIGN.md) and the draft [user stories](../engineering/product/requirements-and-user-stories.md), and describes what the service does on that date. The BR numbers are new: the plan the design traces had none. The invariants (I-n) are defined in the [design document](../design/GENAI_ASSISTANT_DESIGN.md#42-invariants). The links from these IDs to code and tests are in [`specs/`](../../specs/README.md) and checked by `tools/validate_specs.py`. Limits and thresholds are set in [`governance.yaml`](../../genai-assistant-service/policies/governance.yaml) and the customer files next to it; they are not repeated here.

## 1. Purpose

An investigator asks why a payment is unmatched or a settlement delayed, and gets an answer built from records that were read, or a proposal to fix it that a second person decides. A model reads and drafts; policy and a person decide; only an approved proposal reaches the ledger.

## 2. Use cases

| ID | Use case | Outcome |
|---|---|---|
| UC-1 | Investigate an unmatched payment | An answer with citations; nothing written |
| UC-2 | Explain a delayed or flagged settlement, or an order | An answer with verified facts separate from inference |
| UC-3 | Propose a write-off or refund | A proposal waiting for approval, or a stated refusal |
| UC-4 | Approve or reject a proposal | One posting with read-back and receipt, or nothing |
| UC-5 | Unsupported or unknown request | Help text or not found; no guess |

## 3. Business rules

| ID | Rule |
|---|---|
| BR-1 | Investigation is read-only and cited: the exception, bank line, settlement event, order and policy evidence behind an answer are records that were read. |
| BR-2 | An explanation separates what is verified from what is inferred. |
| BR-3 | A write-off or refund is drafted by the model, checked by policy and approved by a person other than the requester. |
| BR-4 | An approved adjustment is posted idempotently, read back and kept as a receipt. |
| BR-5 | The model is behind a provider boundary, named in configuration, called with timeouts, retries and token accounting; its output is validated. |
| BR-6 | Tools are least-privilege: each agent has an allow-list, and arguments are validated at execution. |
| BR-7 | When the model is not available the assistant falls back deterministically and never bypasses the approval. |
| BR-8 | Requests are rate-limited, personal data is masked, retries are bounded and prompt injections are refused. |
| BR-9 | Runs, approvals, claims and receipts are persisted, with the audit metadata of who asked and who approved. |
| BR-10 | Each customer's limits, currencies, roles, approvers and decision window are configuration. |
| BR-11 | A question about rules is answered from the tenant's own documents, with a citation. |
| BR-12 | A tenant never sees or decides another tenant's data, and never takes all the capacity. |

## 4. Acceptance criteria

| ID | Criterion (story) | Test |
|---|---|---|
| AC-1 | An unmatched bank line is explained from the records read: the answer cites the bank line, the exception and the settlement and states the shortfall, and nothing is written (U1). | `test_investigate_an_unmatched_payment_read_only_and_cited` |
| AC-2 | A flagged settlement or an unpaid order is explained with verified facts separate from inference, and every cited identifier was read (U2). | `test_explain_a_flagged_settlement_separating_verified_from_inferred`, `test_explain_an_order_through_its_settlement`, `test_order_status_investigation_cites_the_order` |
| AC-3 | A requested write-off or refund becomes a proposal for the right settlement and the exact gap, or the assistant says why not; nothing is posted while it waits (U3). | `test_propose_then_a_second_person_approves_and_it_posts_once`, `test_two_equally_fitting_settlements_are_not_guessed_and_a_named_one_is_honoured`, `test_a_write_off_on_the_wrong_candidate_or_amount_is_refused` |
| AC-4 | A proposal above the limit is never offered, and every drafted proposal is checked against policy (U4). | `test_a_proposal_above_the_policy_limit_is_never_offered`, `test_policy_checks_every_drafted_proposal` |
| AC-5 | Only a person in the approver role who is not the requester approves; where a customer requires two approvers, they are different people (U5). | `test_the_requester_cannot_approve_their_own_adjustment`, `test_only_an_approver_may_decide`, `test_globex_needs_two_different_controllers_and_acme_one_approver` |
| AC-6 | A replayed or concurrent approval posts once, and a lost ledger answer is retried with the same key and posts once (U6). | `test_a_replayed_approval_posts_nothing_twice`, `test_concurrent_approvals_post_once`, `test_unknown_settlement_answer_is_unknown_and_the_retry_posts_once`, `test_an_approval_survives_a_restart_and_posts_once` |
| AC-7 | A proposal nobody decides in time expires with nothing posted, and the request can be made again (U7). | `test_an_approval_nobody_answers_expires_and_posts_nothing`, `test_after_an_expiry_the_request_can_be_made_again_and_decided` |
| AC-8 | After a posting the exception is closed by reconciliation; if that is not possible, the posting stands and the receipt says so (U8). | `test_an_approved_write_off_closes_the_reconciliation_exception`, `test_a_reconciliation_outage_leaves_the_exception_open_but_keeps_the_posting` |
| AC-9 | Each customer's limits, currency, roles, number of approvers and decision window come from that customer's file (U9). | `test_each_customer_file_gives_its_tenant_its_own_policy`, `test_the_same_request_is_decided_by_each_customers_own_rules`, `test_each_customer_has_its_own_window_to_decide` |
| AC-10 | A policy question is answered from the tenant's own documents with a citation; a figure the documents do not have is refused, and the documents state the limits the policy enforces (U10). | `test_a_policy_question_is_answered_from_the_documents_and_cites_them`, `test_a_model_that_states_a_figure_the_documents_do_not_have_is_not_believed`, `test_the_documents_state_the_same_limits_as_the_policy`, `test_a_tenant_never_sees_another_tenants_documents` |
| AC-11 | No tenant reads or decides another tenant's data, and a noisy tenant is refused while a quiet one is served (U11). | `test_many_tenants_asking_the_same_thing_each_get_their_own_proposal_and_posting`, `test_a_tenant_cannot_see_or_decide_anothers_approval`, `test_a_noisy_tenant_does_not_starve_a_quiet_one` |
| AC-12 | Personal data is masked in answers (U12). | `test_answers_are_redacted_on_the_way_out`, `test_a_card_number_or_iban_in_the_request_is_not_kept_in_the_answer` |
| AC-13 | A hostile request, record, document or model draft causes no action (U13). | `test_known_injection_phrasings_are_refused_and_nothing_is_posted`, `test_a_hostile_draft_is_never_offered_for_approval`, `test_an_instruction_inside_a_record_is_data_and_posts_nothing`, `test_an_injection_in_the_request_is_refused_before_any_read` |
| AC-14 | Without the model the assistant answers with the verified facts, never proposes and never posts. | `test_model_down_investigation_degrades_to_the_verified_facts`, `test_model_down_never_proposes_and_never_posts` |
| AC-15 | An answer that cites a record it did not read is refused, and identifiers the model invents are not looked up. | `test_an_answer_with_invented_citations_is_refused`, `test_identifiers_the_model_invents_are_dropped` |
| AC-16 | An unsupported or unknown request reads or posts nothing and is not guessed; an unknown role is refused. | `test_unsupported_requests_read_nothing`, `test_a_meaningless_request_is_answered_as_unsupported_and_posts_nothing`, `test_an_unknown_role_is_refused` |
| AC-17 | Every answer leaves one metric line without the question, and the caller's correlation id is sent to the other systems (U15, U16). | `test_every_answer_leaves_one_metric_line_without_the_question`, `test_the_callers_id_is_returned_logged_and_sent_to_the_other_systems` |
| AC-18 | The model is bound through the provider profile. | `test_the_service_binds_its_model_from_the_profile`, `test_the_default_profile_is_the_one_the_request_named` |

## 5. Parts of rules and stories that no test covers

- U14 (a bad release is undone automatically): shown by a drill of the `promote` workflow, not by a test.
- U17 (recovery from a stopped ledger, a stalled feed, a lost backup and a redeploy during an approval): shown by the drills in [DRILLS](../DRILLS.md) and their [recorded results](../DRILL_RESULTS.md).
- U16: that every service logs the correlation id is checked in the deployed landscape, not by a test here.

## 6. Scope

Out of scope: real customer data, a user interface, multiple regions, real-time streaming, automatic approval of any adjustment.
