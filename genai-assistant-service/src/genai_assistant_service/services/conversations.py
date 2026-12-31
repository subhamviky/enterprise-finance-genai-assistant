"""Owner-only history. Only verified references survive a turn."""
import os
import re
from dataclasses import dataclass, replace
from uuid import NAMESPACE_URL, uuid4, uuid5
from typing import Any, Dict, Iterable, Optional, Tuple

from e2a import Identity, TurnAnswer, run_turn
from e2a.conversation import ConversationConflict, InMemoryConversationStore, WorkflowRef

from .adaptive import investigate
from .assistant import AssistantRequest, ConversationScope, Forbidden, NotFound
from .evidence import LINE_ID, ORDER_ID, SETTLEMENT_ID, reference

PROPOSE = re.compile(r"propose (?:an? )?adjustment(?: for (?:that|this|the previous) (?:line|record))?[.?!]?", re.I)
STATUS = re.compile(r"(?:(?:what is|what's) (?:the )?)?(?:approval |adjustment )?status[.?!]?", re.I)


def reply(status, answer, **extra):
    return dict(status=status, answer=answer, citations=[], **extra), ()


@dataclass(frozen=True)
class TurnRequest:
    """One turn to route: who asks what, and the turns that came before."""
    identity: Identity
    who: Any                        # the caller: tenant_id, user_id, role
    text: str
    messages: Iterable[Any]         # the closed turns (Conversations.entries)
    correlation_id: Optional[str]
    dispatch_id: str


class Conversations:
    def __init__(self, service):
        self.service = service
        backend = os.getenv("GENAI_CONVERSATION_BACKEND", "memory")
        if backend == "firestore":
            if os.getenv("GENAI_STATE_BACKEND") != "firestore":
                raise ValueError("Durable conversations require durable approvals and claims")
            from google.cloud import firestore
            from e2a_adapters.gcp import FirestoreConversationStore
            client = firestore.Client(project=os.getenv("GOOGLE_CLOUD_PROJECT"),
                                      database=os.getenv("FIRESTORE_DATABASE", "(default)"))
            collection = os.getenv("GENAI_CONVERSATION_COLLECTION", "genai_conversations")
            if collection == os.getenv("GENAI_FIRESTORE_COLLECTION", "genai"):
                raise ValueError("Use a dedicated conversation collection")
            self.store = FirestoreConversationStore(client, collection, retention_seconds=1800,
                                                    redact=lambda _: "")
        elif backend == "memory":
            self.store = InMemoryConversationStore(retention_seconds=1800, redact=lambda _: "")
        else:
            raise ValueError("GENAI_CONVERSATION_BACKEND must be memory or firestore")

    def identity(self, who):
        policy = self.service.book.for_tenant(who.tenant_id)
        if not who.user_id or not who.tenant_id or any(who.role not in policy.entitlements.get(name, [])
                for name in ("IntentAgent", "EvidenceAgent", "InvestigatorAgent")):
            raise Forbidden("conversation unavailable")
        return Identity(who.tenant_id, who.user_id)

    def create(self, who):
        identity = self.identity(who)
        cid = uuid4().hex
        self.store.create(identity, cid, participants=frozenset({identity.subject}))
        return dict(conversation_id=cid, version=0)

    def turn(self, who: Any, cid: str, body: Any, correlation: Optional[str]) -> Dict[str, Any]:
        """One turn on E2A's run_turn(): it is reserved before any model runs, so two requests, two instances or a
        retry never run it twice. No question or answer text is stored. The store has two entries per turn; the
        public version counts turns."""
        identity = self.identity(who)
        try:
            history = self.store.load(identity, cid)
            mid, version = str(body.turn_id), history.version // 2
            closed = next((m for m in history.messages if m.message_id == mid), None)
            if closed is not None and closed.status == "FAILED":      # its request ended with an error
                return self.recovered(who, cid, mid, version, correlation)
            if closed is not None or version != body.expected_version or version >= 64:
                raise ConversationConflict()
            answers = []

            def work(_: Any, key: str) -> TurnAnswer:
                answer, refs = self.route(TurnRequest(identity, who, body.text.strip(), self.entries(who, cid, history),
                                                      correlation, self.dispatch_id(cid, mid)))
                answers.append(answer)
                workflow = (WorkflowRef(answer["approval_id"], answer["status"])
                            if answer.get("approval_id") else None)
                return TurnAnswer("", evidence=refs, workflow=workflow, remember=False)

            result = run_turn(self.store, identity, cid, mid, "(not stored)", work, expected_version=history.version)
            if result.status != "DONE":                               # still running, or its process stopped
                return self.recovered(who, cid, mid, result.version // 2, correlation)
            return dict(answers[0], conversation_id=cid, turn_id=mid, version=result.version // 2,
                        correlation_id=correlation)
        except PermissionError as exc:
            raise NotFound("Conversation unavailable. Check approvals before retrying.") from exc

    @staticmethod
    def dispatch_id(cid, mid):
        return uuid5(NAMESPACE_URL, f"urn:genai:conversation:{cid}:{mid}").hex

    def recovered(self, who, cid, mid, version, correlation):
        """What a turn without a stored answer led to, from the approvals alone. Nothing runs again."""
        result = dict(status="UNRESOLVED", answer="No result was stored. Check approvals before asking again.",
                      citations=[])
        approval = self.service.approvals.for_conversation_dispatch(who.tenant_id, who.user_id,
                                                                    self.dispatch_id(cid, mid))
        if approval:
            key = approval["approval_id"]
            result.update(status=approval["status"], answer="Approval " + approval["status"], approval_id=key,
                          receipt=self.service.approvals.receipt(who.tenant_id, key))
        return dict(result, conversation_id=cid, turn_id=mid, version=version, correlation_id=correlation)

    def entries(self, who, cid, history):
        """The closed turns. A failed one is linked to the approval it may have opened before it failed, so that the
        conversation cannot propose the same adjustment again."""
        for entry in history.messages:
            if entry.message_id.startswith("pending:"):
                continue
            if entry.status == "FAILED":
                approval = self.service.approvals.for_conversation_dispatch(
                    who.tenant_id, who.user_id, self.dispatch_id(cid, entry.message_id))
                if approval:
                    entry = replace(entry, workflow=WorkflowRef(approval["approval_id"], approval["status"]))
            yield entry

    def route(self, turn_request: TurnRequest) -> Tuple[Dict[str, Any], Tuple[Any, ...]]:
        identity, who, text = turn_request.identity, turn_request.who, turn_request.text
        correlation, dispatch_id = turn_request.correlation_id, turn_request.dispatch_id
        messages = tuple(turn_request.messages)
        service = self.service
        policy = service.book.for_tenant(who.tenant_id)
        if not text or len(text) > policy.max_query_chars or any(re.search(p, text) for p in policy.injection_patterns):
            return reply("REFUSED", "Question refused.")
        workflow = next((m.workflow for m in reversed(messages) if m.workflow), None)
        if STATUS.fullmatch(text) and workflow:
            key = workflow.workflow_id
            row = service.approvals.get(who.tenant_id, key)
            if not row or row["requested_by"] != who.user_id:
                raise NotFound("approval unavailable")
            return reply(row["status"], "Approval " + row["status"], approval_id=key,
                         receipt=service.approvals.receipt(who.tenant_id, key))

        # A failed, ambiguous or different lookup clears focus. A policy citation preserves it.
        prior = next((m.evidence for m in reversed(messages)
                      if not m.evidence or not all(r.source_id.startswith("doc:") for r in m.evidence)), ())
        previous = next((r.source_id[5:] for r in prior if r.source_id.startswith("line:")), None)
        lines = LINE_ID.findall(text)
        records = len(lines) + len(ORDER_ID.findall(text)) + len(SETTLEMENT_ID.findall(text))
        clarify = reply("CLARIFY", "Specify one bank line, order or settlement.")
        if records > 1 or len(set(re.findall(r"\bL-[0-9]+\b", text))) > 1:
            return clarify

        def request_for(question: str) -> AssistantRequest:
            return AssistantRequest(question, who.tenant_id, who.user_id, who.role, correlation_id=correlation)

        if re.search(r"\b(propose|adjust\w*|write[ -]?off|refund|post|approve|reject|dispute)\b", text, re.I):
            if (not PROPOSE.fullmatch(text) or not previous or workflow or len(prior) != 2
                    or who.role not in policy.entitlements.get("ProposalAgent", [])):
                return reply("CLARIFY", "Review the record and existing approvals before requesting an adjustment.")
            return service.ask_traced(request_for(text + " for bank line " + previous), ConversationScope(
                expected_evidence=prior, conversation_dispatch_id=dispatch_id))[0], ()
        if re.search(r"\b(surcharges?|fees?)\b", text, re.I) and not records:
            return investigate(service, identity, who.role, text, None, True, correlation)
        if not records and re.search(r"\b(policy|limits?|procedures?|rules?)\b", text, re.I):
            return service.ask_traced(request_for(text), ConversationScope(read_only=True))[0], ()
        if lines and re.search(r"cost|difference|higher|discrepancy|surcharge", text, re.I):
            return investigate(service, identity, who.role, text, lines[0], False, correlation)
        if not records:
            if not previous or not re.search(r"\b(previous|prior|that|this|it|same|earlier)\b", text, re.I):
                return clarify
            return investigate(service, identity, who.role, text, previous, False, correlation)
        answer, state = service.ask_traced(request_for(text), ConversationScope(read_only=True))
        refs = tuple(reference(e["id"], e["data"]) for e in state.get("evidence", [])
                     if e["source"] in ("line", "recon") and e["id"] in answer.get("citations", []))
        return answer, refs
