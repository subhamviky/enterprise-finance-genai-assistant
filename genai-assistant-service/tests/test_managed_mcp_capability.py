"""Offline wire-level test of the actual managed MCP adapter behind E2A capability dispatch.

No deployed gateway, provider credentials or real external MCP server are claimed.
"""
import httpx
import pytest

pytest.importorskip("e2a_orchestration")
pytest.importorskip("e2a_managed")

from e2a import Identity, ReadAccess, RequestContext, TurnBudget
from e2a_managed.mcp_gateway import BearerGatewayTool
from genai_assistant_service.services.exception_capability import exception_read


def test_actual_managed_gateway_adapter_is_authorized_and_tenant_bound():
    seen = []

    def handler(request):
        body = __import__("json").loads(request.content)
        seen.append((request.headers, body))
        assert str(request.url) == "https://gateway.invalid/mcp"
        assert request.headers["authorization"] == "Bearer fixture-token"
        assert request.headers["x-tenant-id"] == "acme"
        assert body["method"] == "tools/call"
        assert body["params"] == {"name": "exception", "arguments": {"query": "current"}}
        return httpx.Response(200, json={
            "jsonrpc": "2.0", "id": body["id"],
            "result": {"content": [{"type": "text", "text": '{"signal":"compare"}'}]},
        })

    gateway = BearerGatewayTool(
        config={"mcp_server_url": "https://gateway.invalid/mcp", "auth_token": "fixture-token"},
        tool_name="exception", transport=httpx.MockTransport(handler),
    )

    async def mcp_binding(args, ctx):
        result = await gateway.execute(args.model_dump(), {"retries": 0}, ctx=ctx)
        if not result.get("physical_success"):
            raise PermissionError("gateway refused the read")
        # The adapter returns MCP's protocol envelope; the application owns typed projection.
        payload = result.get("result", {})
        items = payload.get("content", [])
        if len(items) != 1 or items[0].get("type") != "text":
            raise ValueError("invalid gateway result")
        return __import__("json").loads(items[0]["text"])

    async def direct(args, ctx):
        pytest.fail("direct fallback must not run after successful gateway call")

    identity = Identity("acme", "ana")
    def allow(who, args):
        return who == identity and args.query == "current"

    descriptor = exception_read(identity, allow, direct, order=("mcp", "direct"),
                                fixture_mcp=mcp_binding, max_attempts=2)
    budget = TurnBudget({"adaptive_tool_calls": 8, "adaptive_concurrency": 1})
    ctx = RequestContext.begin(tenant_id="acme", correlation_id="gateway-fixture")
    result = ReadAccess(ctx, tools={"lookup": descriptor.bind(identity, budget)}).call(
        "lookup", {"query": "current"})
    assert result["status"] == "COMPLETED"
    assert result["implementation_id"] == "finance.mcp"
    assert result["body"] == {"signal": "compare"}
    assert len(seen) == 1


def test_denied_capability_never_reaches_gateway():
    calls = []
    identity = Identity("acme", "ana")

    async def forbidden(args, ctx):
        calls.append("invoked")
        return {"signal": "compare"}

    descriptor = exception_read(identity, lambda *_: False, forbidden,
                                order=("mcp", "direct"), fixture_mcp=forbidden)
    budget = TurnBudget({"adaptive_tool_calls": 8, "adaptive_concurrency": 1})
    ctx = RequestContext.begin(tenant_id="acme", correlation_id="denied")
    result = ReadAccess(ctx, tools={"lookup": descriptor.bind(identity, budget)}).call(
        "lookup", {"query": "current"})
    assert result["status"] == "DENIED"
    assert calls == []
