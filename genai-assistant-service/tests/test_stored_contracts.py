"""Lock on what stored data depends on: record keys and field names, the idempotency key, the request fingerprint,
the ledger reference, the state a waiting approval stores and the ids a conversation keeps. Records written before a
change must still be read and completed after it, so these values are written out here. A test that needs a new value
here means behaviour changed."""
import pytest

from genai_assistant_service.services.evidence import reference
from genai_assistant_service.services.state import state_ports
from genai_assistant_service.workflow.investigation_workflow import InvestigationWorkflow
from genai_assistant_service.services.assistant import AssistantRequest

SETTLEMENT = "5e0c3b8a-1f2d-4c6e-9a7b-000000000001"
PROPOSAL = {"action": "WRITE_OFF", "settlement_id": SETTLEMENT, "amount": "12.50", "currency": "EUR",
            "reason": "bank line short by 12.50 EUR"}
FINGERPRINT = "a57f3fd82785385befee81acbee7b4d5502fb7951770ff6d27dacf150c620805"
KEY = "genai-a57f3fd82785385befee81acbee7b4d5"
REQUEST = "Propose a write-off for bank line L-1001"
APPROVAL_FIELDS = {"approval_id", "tenant_id", "requested_by", "status", "proposal", "query", "citations",
                   "decided_by", "created_at", "approvers"}
CHECKPOINT_FIELDS = {"tenant_id", "status", "step", "state", "idempotency_key", "correlation_id", "fingerprint",
                     "effect", "requested_by", "reason", "created_at", "expires_at", "checkpoint_id"}
APPROVAL_STATE_FIELDS = {"tenant_id", "user_id", "role", "query", "correlation_id", "steps", "trajectory", "intent",
                         "line_id", "intent_by", "response", "evidence", "evidence_gaps", "settlements",
                         "cumulative_tokens_used", "proposal", "idempotency_key"}
RECEIPT_FIELDS = {"outcome", "status", "adjustment_id", "read_back", "approved_by", "idempotency_key", "detail",
                  "exception", "approvers"}


@pytest.fixture
def stores():
    return state_ports({})                        # the in-memory rows and claims, whatever the environment names


@pytest.fixture
def stored_assistant(make_assistant, stores):
    return make_assistant(state=stores)


def test_the_idempotency_key_and_fingerprint():
    workflow = InvestigationWorkflow()
    state = {"tenant_id": "acme", "user_id": "ana@acme.example", "line_id": "L-1001", "proposal": PROPOSAL}
    assert workflow._generate_idempotency_key(state, None) == KEY
    assert workflow._request_fingerprint(state, None) == FINGERPRINT


def test_record_keys_fields_claim_and_receipt(stored_assistant, stores, monkeypatch, landscape):
    rows, claims = stores
    written, claimed = {}, []
    put, claim = rows.put_if_version, claims.claim

    def put_if_version(key, value, version, *args, **kwargs):
        written.setdefault(key, []).append(value)
        return put(key, value, version, *args, **kwargs)

    def claim_recorded(key, *args, **kwargs):
        claimed.append((key, kwargs["tenant_id"], kwargs["fingerprint"]))
        return claim(key, *args, **kwargs)

    monkeypatch.setattr(rows, "put_if_version", put_if_version)
    monkeypatch.setattr(claims, "claim", claim_recorded)
    asked = stored_assistant.ask(AssistantRequest(REQUEST, "acme", "ana@acme.example", "investigator"))
    approval_id = asked["approval_id"]
    waiting = written[f"approval:{approval_id}"][0]

    assert set(waiting) == {"approval", "checkpoint"}
    assert set(waiting["approval"]) == APPROVAL_FIELDS
    assert set(waiting["checkpoint"]) == CHECKPOINT_FIELDS
    assert APPROVAL_STATE_FIELDS <= set(waiting["checkpoint"]["state"])
    assert waiting["checkpoint"]["idempotency_key"] == KEY
    assert waiting["checkpoint"]["fingerprint"] == FINGERPRINT
    assert written["approvals:acme"][0] == {"ids": [approval_id]}

    stored_assistant.approve(approval_id, "acme", "bo@acme.example", "finance-approver")

    assert claimed[0] == (KEY, "acme", FINGERPRINT)
    assert set(written) == {f"approval:{approval_id}", "approvals:acme", f"receipt:acme:{approval_id}"}
    receipt = written[f"receipt:acme:{approval_id}"][0]
    assert set(receipt) == RECEIPT_FIELDS
    assert set(receipt["exception"]) == {"line_id", "closed", "status", "detail"}


def test_an_approval_stored_by_an_earlier_version_is_decided_once(stored_assistant, stores, landscape):
    rows, _ = stores
    approval_id, created = "3a29d924-d292-e295-7a22-55618cd6bdb1", stored_assistant.approvals._clock()
    state = {"tenant_id": "acme", "user_id": "ana@acme.example", "role": "investigator", "query": REQUEST,
             "correlation_id": "earlier", "intent": "PROPOSE", "line_id": "L-1001", "intent_by": "rules",
             "proposal": PROPOSAL, "idempotency_key": KEY, "trajectory": [], "evidence_gaps": [],
             "evidence": [{"id": "line:L-1001", "source": "line", "summary": "Bank statement line L-1001", "data": {}}],
             "steps": [{"step": "execute", "agent": "ExecutionAgent", "status": "PAUSED"}]}
    rows.put_if_version(f"approval:{approval_id}", {
        "approval": {"approval_id": approval_id, "tenant_id": "acme", "requested_by": "ana@acme.example",
                     "status": "PENDING", "proposal": PROPOSAL, "query": REQUEST, "citations": ["line:L-1001"],
                     "decided_by": None, "created_at": created, "approvers": []},
        "checkpoint": {"tenant_id": "acme", "status": "PENDING", "step": "execute", "state": state,
                       "idempotency_key": KEY, "correlation_id": "earlier", "fingerprint": FINGERPRINT,
                       "effect": None, "requested_by": "ana@acme.example",
                       "reason": "an adjustment waits for a finance-approver (four eyes)", "created_at": created,
                       "expires_at": None, "checkpoint_id": approval_id}}, None)
    rows.put_if_version("approvals:acme", {"ids": [approval_id]}, None)

    assert [a["approval_id"] for a in stored_assistant.approvals.list("acme", "PENDING")] == [approval_id]
    done = stored_assistant.approve(approval_id, "acme", "bo@acme.example", "finance-approver")

    assert done["status"] == "COMPLETED" and done["receipt"]["idempotency_key"] == KEY
    posted = [c for c in landscape.calls if c["method"] == "POST" and c["path"].endswith("/adjustments")]
    assert [c["key"] for c in posted] == [KEY]
    assert rows.get(f"receipt:acme:{approval_id}")["approvers"] == ["bo@acme.example"]


def test_the_ledger_reference():
    from types import SimpleNamespace
    from genai_assistant_service.agents.execution_agent import ExecutionAgent
    ctx = SimpleNamespace(idempotency_key=KEY)
    assert ExecutionAgent._reference({"line_id": "L-1001"}, ctx) == f"genai:L-1001:{KEY}"
    assert ExecutionAgent._reference({}, ctx) == f"genai-{KEY}"


def test_the_version_of_a_record_a_conversation_refers_to():
    kept = reference("line:L-1001", {"line_id": "L-1001", "amount": "987.50"})
    assert (kept.source_id, kept.version) == ("line:L-1001", "729abfa62437c304be0ee87d732f08ea1c7016f902dfaed72889d8d1a6555d35")


def test_the_dispatch_id_of_a_turn():
    pytest.importorskip("e2a_orchestration")      # conversations are the optional "adaptive" extra
    from genai_assistant_service.services.conversations import Conversations
    assert Conversations.dispatch_id("c1", "t1") == "ad15461a4f345416bc5901f215174b07"
