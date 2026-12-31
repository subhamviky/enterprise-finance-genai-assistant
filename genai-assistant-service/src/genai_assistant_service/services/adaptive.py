"""Read-only R2 integration. The model can select sources, never record IDs or answer text."""
import re
from decimal import Decimal, DecimalException
from typing import Any, Dict

from e2a import RequestContext, TurnBudget
from e2a_orchestration.adaptive.agents import AdaptiveEvidenceAgent
from e2a_orchestration.adaptive.middleware import Prices
from e2a_orchestration.tools.governed_tools import Read

from . import documents
from .evidence import reference
from .exception_capability import exception_read
from .governance import governing


class BoundRead:
    material = False

    def __init__(self, tool, args, select):
        self.tool, self.args, self.select = tool, args, select
        self.record = None

    async def execute(self, payload: Any, config: Dict[str, Any], ctx: RequestContext,
                      **kwargs: Any) -> Dict[str, Any]:
        if self.tool is None:
            body = documents.store().search(ctx.tenant_id, self.args, max_results=1)
        else:
            if self.tool.material:
                raise PermissionError("read only")
            result = await self.tool.execute(self.args, config=config, ctx=ctx)
            if not result.get("physical_success"):
                return {"physical_success": False}
            body = result["body"]
        record = self.select(body)
        if record.get("tenant_id", ctx.tenant_id) != ctx.tenant_id:
            raise PermissionError("wrong tenant")
        self.record = record
        # A closed vocabulary prevents a payer reference from becoming an instruction.
        signal = "found"
        if self.args == {"params": {}}:
            signal = ("compare" if record.get("status") == "OPEN" and len(record.get("candidates") or []) == 1
                      else "stop")
        return {"physical_success": True, "body": signal}


class FinanceEvidence(AdaptiveEvidenceAgent):
    def run(self, state, *args, **kwargs):
        state.update(role=self.role, intent="INVESTIGATE", tenant_id=self.identity.tenant_id)
        return super().run(state, *args, **kwargs)


def investigate(service, identity, role, text, line, policy_question, correlation):
    tenant = identity.tenant_id
    policy = service.book.for_tenant(tenant)
    tools = service.config["tools"]
    if policy_question:
        bound = {"policy": BoundRead(None, text + " transfer fee short payment", lambda rows: rows[0])}
    else:
        bound = {
            "get_reconciliation_exception": BoundRead(
                tools["get_reconciliation_exception"], {"params": {}},
                lambda rows: next(row for row in rows if row["line_id"] == line)),
            "get_bank_line": BoundRead(tools["get_bank_line"], {"line_id": line}, lambda row: row),
        }

    def authorized(who, name, args):
        if name == "get_bank_line":
            case = bound["get_reconciliation_exception"].record or {}
            if case.get("status") != "OPEN" or len(case.get("candidates") or []) != 1:
                return False
        return (who == identity and args == {"query": "current"} and name in bound
                and bound[name].record is None
                and (name == "policy" or name in policy.tools["EvidenceAgent"]))

    def complete(_, facts):
        if not policy_question and len(facts) == 1 and facts[0]["untrusted_data"] == "stop":
            return True
        return {f["source"] for f in facts} == set(bound)

    config = dict(service.config, tools=dict(bound), adaptive_tokens=int(policy.max_token_budget),
                  adaptive_concurrency=1)
    reads = {name: Read("Read current record. Use query=current once.", lambda r: r["body"]) for name in bound}
    ctx = budget = None
    mode = service.exception_capability
    if not policy_question and mode != "legacy":
        name = "get_reconciliation_exception"
        exception = config["tools"].pop(name)

        async def direct(args, ctx):
            result = await exception.execute(args.model_dump(), dict(config, retries=0), ctx)
            if not result["physical_success"]:
                raise PermissionError("exception evidence unavailable")
            return {"signal": result["body"]}

        def may_read_exception(who, args):
            return authorized(who, name, args.model_dump())

        order = ("direct", "specialist") if mode == "direct" else ("specialist", "direct")
        reads[name] = exception_read(identity, may_read_exception, direct, order=order)
        ctx = RequestContext.begin(tenant_id=tenant, correlation_id=correlation, config=config)
        budget = TurnBudget(config, deadline=ctx.deadline)

    agent = FinanceEvidence(
        identity=identity, config=config, reads=reads, authorize=authorized, redact=policy.redact,
        evaluate=complete, prices=Prices(4), reuse_prepared_answer=True,
    )
    agent.allowed_tools = set(bound)
    agent.role = role
    with service._admit(tenant), service.governance.limiter.slot(), governing(tenant):
        result = agent.investigate(text, ctx=ctx, budget=budget, history=[
            "Read policy." if policy_question else
            "Read exception first. Only read bank line for compare. Finish on stop."])
    failure = dict(status="UNVERIFIED", answer="Unable to verify the evidence.", citations=[],
                   correlation_id=correlation, usage=result["adaptive_usage"])
    if result["evaluation"] != "ACCEPTED":
        return failure, ()
    if policy_question:
        doc = bound["policy"].record
        if any(re.search(pattern, doc["summary"]) for pattern in policy.injection_patterns):
            return failure, ()
        refs = (reference(doc["id"], doc["summary"]),)
        answer = doc["summary"] + " This policy alone cannot confirm a surcharge on a particular payment."
    else:
        case, paid = bound["get_reconciliation_exception"].record, bound["get_bank_line"].record
        candidates = case.get("candidates") or []
        if not paid or paid.get("line_id") != line or len(candidates) != 1 or case.get("status") != "OPEN":
            return failure, ()
        candidate = candidates[0]
        currency = paid.get("currency")
        if (not isinstance(currency, str) or currency != candidate.get("currency")
                or not re.fullmatch("[A-Z]{3}", currency)):
            return failure, ()
        try:
            difference = Decimal(str(candidate.get("amount"))) - Decimal(str(paid.get("amount")))
        except DecimalException:
            return failure, ()
        if not difference.is_finite() or difference.adjusted() > 30:
            return failure, ()
        answer = (f"Bank line {line} compared with the candidate settlement shows a "
                  f"{'short payment' if difference > 0 else 'surplus' if difference < 0 else 'difference'} "
                  f"of {abs(difference):.2f} {currency}. The records do not establish the cause.")
        refs = (reference("recon:" + line, case), reference("line:" + line, paid))
    return dict(failure, status="COMPLETED", answer=policy.redact(answer), citations=[r.source_id for r in refs]), refs
