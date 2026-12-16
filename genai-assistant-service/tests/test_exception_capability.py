import pytest

pytest.importorskip("e2a_orchestration")

from e2a import (CapabilityReadUnavailable, Identity, MCPToolService, ReadAccess, RequestContext, TurnBudget)
from genai_assistant_service.services.exception_capability import exception_read


IDENTITY = Identity("acme", "ana")
PAYLOAD = {"query": "current"}


class FixtureMCP(MCPToolService):
    async def _send_request(self, endpoint, body, **kwargs):
        assert endpoint == "https://fixture.invalid/mcp"
        assert kwargs["tenant_id"] == "acme"
        assert body["params"] == {"name": "exception", "arguments": PAYLOAD}
        return {"physical_success": True, "body": {"signal": "compare"}}


@pytest.mark.parametrize("order,expected", [
    (("specialist", "mcp", "direct"), "specialist"),
    (("mcp", "specialist", "direct"), "mcp"),
    (("direct", "specialist", "mcp"), "direct"),
])
def test_equivalent_priority_bindings(order, expected):
    assert resolve(order)["implementation_id"] == f"finance.{expected}"


def test_missing_fixture_and_explicit_replay_safe_failure():
    assert resolve(("mcp", "direct"), include_mcp=False)["implementation_id"] == "finance.direct"
    result = resolve(("direct", "mcp"), unavailable=True)
    assert result["implementation_id"] == "finance.mcp"
    assert result["attempts"] == 2


def test_denial_and_exhaustion_stop_selection():
    assert resolve(("direct", "mcp"), authorized=False)["status"] == "DENIED"
    assert resolve(("direct", "mcp"), unavailable=True, tool_calls=1)["status"] == "EXHAUSTED"
    assert resolve(("specialist", "direct"), tool_calls=1, exhausted=True)["status"] == "EXHAUSTED"


def resolve(order, *, include_mcp=True, unavailable=False, authorized=True, tool_calls=8, exhausted=False):
    async def direct(args, ctx):
        assert args.query == "current" and ctx.tenant_id == "acme"
        if unavailable:
            raise CapabilityReadUnavailable("fixture transport unavailable")
        return {"signal": "compare"}

    mcp = FixtureMCP()

    async def fixture_mcp(args, ctx):
        result = await mcp.execute(args.model_dump(), {"retries": 0}, ctx=ctx,
                                   mcp_server_url="https://fixture.invalid/mcp", mcp_tool_name="exception")
        assert result["physical_success"] is True
        return result["body"]

    def allow(who, args):
        return authorized and who == IDENTITY and args.query == "current"

    read = exception_read(IDENTITY, allow, direct, order=order,
                          fixture_mcp=fixture_mcp if include_mcp else None, max_attempts=2)
    budget = TurnBudget({"adaptive_tool_calls": tool_calls, "adaptive_concurrency": 1})
    if exhausted:
        with budget.reserve("tool", depth=1, cost_micros=0):
            pass
    ctx = RequestContext.begin(tenant_id="acme", correlation_id="fixture")
    access = ReadAccess(ctx, tools={"lookup": read.bind(IDENTITY, budget)})
    result = access.call("lookup", PAYLOAD)
    if result["physical_success"]:
        assert result["body"] == {"signal": "compare"}
        assert result["capability_id"] == "finance.reconciliation_exception"
        assert result["version"] == 1
    return result
