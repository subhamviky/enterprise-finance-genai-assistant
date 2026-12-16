"""Trusted C5 routing for a turn's already-authorized reconciliation exception."""
from typing import Literal

from pydantic import BaseModel, ConfigDict

from e2a import (BaseAgent, BudgetExceeded, CapabilityReadTool, CapabilityRegistry, CapabilitySpec,
                 ImplementationBinding, LocalAgentDelegate, LocalAgentExecutor, ToolDenied)
from e2a_orchestration.tools.governed_tools import LogicalRead


class CurrentException(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Literal["current"]


class ExceptionSignal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    signal: Literal["compare", "stop"]


_EXECUTOR = LocalAgentExecutor(max_workers=2)


class ExceptionSpecialist(BaseAgent):
    """Deterministic specialist over one scoped source."""

    def _prepare(self, state, ctx, io_read):
        result = io_read.call("exception_source", state["arguments"])
        if result["status"] == "EXHAUSTED":
            raise BudgetExceeded("exception evidence budget exhausted")
        if not result["physical_success"]:
            raise ToolDenied("exception evidence unavailable")
        state["response"] = result["body"]

    def _build_messages(self, state, ctx):
        return None


def exception_read(identity, authorize, direct, *, order, fixture_mcp=None, max_attempts=1):
    """Build a request-owned logical descriptor. The MCP alternative is fixture-only."""
    def binding(name, handler, priority, *, kind="service", transport="local"):
        return ImplementationBinding(f"finance.{name}", 1, (1,), kind, transport, "read",
                                     priority, handler, authorize, cost_micros=0)

    def spec(name, bindings):
        return CapabilitySpec(f"finance.{name}", 1, "Read the current reconciliation exception. Use query=current.",
                              CurrentException, ExceptionSignal, "read", authorize, bindings)

    leaf = spec("exception_source", (binding("exception_source", direct, 0),))
    source = CapabilityReadTool(CapabilityRegistry([leaf]), leaf.capability_id, 1, identity=identity,
                                granted_implementations={"finance.exception_source"})
    specialist = LocalAgentDelegate(
        _EXECUTOR, ExceptionSpecialist, lambda response: response,
        config={"tools": {"exception_source": source}}, granted_tools={"exception_source"},
    )
    choices = {
        "direct": (direct, "service", "local"),
        "specialist": (specialist, "agent", "local"),
    }
    if fixture_mcp is not None:
        choices["mcp"] = (fixture_mcp, "service", "mcp")
    available = []
    for priority, name in enumerate(order):
        if name in choices:
            handler, kind, transport = choices[name]
            available.append(binding(name, handler, priority, kind=kind, transport=transport))
    capability = spec("reconciliation_exception", tuple(available))
    return LogicalRead(
        CapabilityRegistry([capability]), capability.capability_id, capability.version,
        frozenset(item.implementation_id for item in available), lambda body: body["signal"],
        max_attempts=max_attempts,
    )
