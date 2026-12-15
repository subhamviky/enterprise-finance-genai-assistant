"""Owner-only history. Only verified references survive a turn."""
import os
import re
import threading
from uuid import NAMESPACE_URL, uuid4, uuid5

from e2a import Identity
from e2a.conversation import (ConversationConflict, ConversationMessage, InMemoryConversationStore,
                              WorkflowRef)

from .adaptive import investigate
from .assistant import Forbidden, NotFound
from .evidence import LINE_ID, ORDER_ID, SETTLEMENT_ID, reference

PROPOSE = re.compile(r"propose (?:an? )?adjustment(?: for (?:that|this|the previous) (?:line|record))?[.?!]?", re.I)
STATUS = re.compile(r"(?:(?:what is|what's) (?:the )?)?(?:approval |adjustment )?status[.?!]?", re.I)


def reply(status, answer, **extra):
    return dict(status=status, answer=answer, citations=[], **extra), ()


class Conversations:
    def __init__(self, service):
        self.service = service
        backend = os.getenv("GENAI_CONVERSATION_BACKEND", "memory")
        self.durable = backend == "firestore"
        if self.durable:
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
        self.lock = threading.Lock()
        self.busy = set()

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

    def turn(self, who, cid, body, correlation):
        identity = self.identity(who)
        if self.durable:
            return self.durable_turn(identity, who, cid, body, correlation)
        with self.lock:
            try:
                history = self.store.load(identity, cid)
            except PermissionError:
                raise NotFound("conversation unavailable")
            mid = str(body.turn_id)
            if (cid in self.busy or history.version != body.expected_version or history.version >= 64
                    or any(m.message_id == mid for m in history.messages)):
                raise ConversationConflict()
            self.busy.add(cid)
        try:
            answer, refs = self.route(identity, who, body.text.strip(), history.messages, correlation)
            workflow = (WorkflowRef(answer["approval_id"], answer["status"])
                        if answer.get("approval_id") else None)
            try:
                updated = self.store.compare_and_append(identity, cid, history.version,
                                                        ConversationMessage(mid, "", refs, workflow))
            except PermissionError:
                raise NotFound("Conversation expired. Check approvals before retrying.")
            return dict(answer, conversation_id=cid, turn_id=mid, version=updated.version,
                        correlation_id=correlation)
        finally:
            with self.lock:
                self.busy.remove(cid)

    def durable_turn(self, identity, who, cid, body, correlation):
        # Admission and completion occupy separate chunks. The public version counts turns.
        mid = str(body.turn_id)
        reservation = "pending:" + mid
        dispatch_id = uuid5(NAMESPACE_URL, f"urn:genai:conversation:{cid}:{mid}").hex
        try:
            history = self.store.load(identity, cid)
            version = history.version // 2
            if history.version % 2:
                if history.messages[-1].message_id != reservation or body.expected_version != version:
                    raise ConversationConflict()
                # A retry may race the first request. Observe authoritative state only.
                approval = self.service.approvals.for_conversation_dispatch(
                    who.tenant_id, who.user_id, dispatch_id)
                result = dict(status="UNRESOLVED", answer="Check approvals before starting a new conversation.",
                              citations=[], version=version)
                if approval:
                    key = approval["approval_id"]
                    result.update(status=approval["status"], answer="Approval " + approval["status"],
                                  approval_id=key, receipt=self.service.approvals.receipt(who.tenant_id, key))
                return dict(result, conversation_id=cid, turn_id=mid, correlation_id=correlation)
            if (version != body.expected_version or version >= 64
                    or any(message.message_id == mid for message in history.messages)):
                raise ConversationConflict()
            self.store.compare_and_append(identity, cid, history.version, ConversationMessage(reservation, ""))
            answer, refs = self.route(identity, who, body.text.strip(), history.messages[1::2],
                                      correlation, dispatch_id=dispatch_id)
            workflow = (WorkflowRef(answer["approval_id"], answer["status"])
                        if answer.get("approval_id") else None)
            self.store.compare_and_append(identity, cid, history.version + 1,
                                          ConversationMessage(mid, "", refs, workflow))
            return dict(answer, conversation_id=cid, turn_id=mid, version=version + 1,
                        correlation_id=correlation)
        except PermissionError as exc:
            raise NotFound("Conversation unavailable. Check approvals before retrying.") from exc

    def route(self, identity, who, text, messages, correlation, *, dispatch_id=None):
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
        args = who.tenant_id, who.user_id, who.role
        if re.search(r"\b(propose|adjust\w*|write[ -]?off|refund|post|approve|reject|dispute)\b", text, re.I):
            if (not PROPOSE.fullmatch(text) or not previous or workflow or len(prior) != 2
                    or who.role not in policy.entitlements.get("ProposalAgent", [])):
                return reply("CLARIFY", "Review the record and existing approvals before requesting an adjustment.")
            return service.ask_traced(text + " for bank line " + previous, *args, correlation_id=correlation,
                                      expected_evidence=prior, conversation_dispatch_id=dispatch_id)[0], ()
        if re.search(r"\b(surcharges?|fees?)\b", text, re.I) and not records:
            return investigate(service, identity, who.role, text, None, True, correlation)
        if not records and re.search(r"\b(policy|limits?|procedures?|rules?)\b", text, re.I):
            return service.ask_traced(text, *args, correlation_id=correlation, read_only=True)[0], ()
        if lines and re.search(r"cost|difference|higher|discrepancy|surcharge", text, re.I):
            return investigate(service, identity, who.role, text, lines[0], False, correlation)
        if not records:
            if not previous or not re.search(r"\b(previous|prior|that|this|it|same|earlier)\b", text, re.I):
                return clarify
            return investigate(service, identity, who.role, text, previous, False, correlation)
        answer, state = service.ask_traced(text, *args, correlation_id=correlation, read_only=True)
        refs = tuple(reference(e["id"], e["data"]) for e in state.get("evidence", [])
                     if e["source"] in ("line", "recon") and e["id"] in answer.get("citations", []))
        return answer, refs
