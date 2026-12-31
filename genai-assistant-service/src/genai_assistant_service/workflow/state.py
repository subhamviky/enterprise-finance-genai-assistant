"""The state of one request: what it brings, and what the agents' hooks and E2A fill in."""
from typing import Any, Dict, List, Optional, TypedDict


class InvestigationState(TypedDict, total=False):
    # the request
    tenant_id: str
    user_id: str
    role: str
    query: str
    correlation_id: Optional[str]
    # set for a turn of a conversation
    conversation_dispatch_id: str
    conversation_read_only: bool
    conversation_blocked: bool
    expected_records: Dict[str, str]
    # filled by the intent agent
    intent: str
    intent_by: str
    line_id: Optional[str]
    settlement_id: Optional[str]
    order_id: Optional[str]
    # filled by the evidence agent
    evidence: List[Dict[str, Any]]
    evidence_gaps: List[str]
    settlements: Dict[str, Dict[str, Any]]
    # filled by the investigator, proposal and execution agents
    answer: Dict[str, Any]
    grounding_failure: str
    proposal: Dict[str, Any]
    proposal_refused: str
    settlement_now: Optional[Dict[str, Any]]
    receipt: Dict[str, Any]
    degraded: bool
    model_errors: List[str]
    errors: List[str]
    # filled by E2A: the outcome of the run
    approved_by: str
    response: Any
    status: str
    replayed: bool
    refusal: Dict[str, Any]
    steps: List[Any]
    trajectory: List[Any]
    checkpoint_id: str
    cumulative_tokens_used: int
