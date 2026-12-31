"""Paired offline read benchmark. Run with poetry run python evals/conversations.py."""
import json
import logging
from math import ceil
from time import perf_counter
from typing import Any, Dict, List, Tuple
from unittest.mock import patch
from uuid import uuid4

from genai_assistant_service.routers.conversations import Turn
from genai_assistant_service.routers.identity import Caller
from genai_assistant_service.services import documents
from genai_assistant_service.services.assistant import AssistantRequest, AssistantService
from genai_assistant_service.services.conversations import Conversations
from genai_assistant_service.standins.landscape import Landscape, S_SHORT
from genai_assistant_service.tools.catalog import tools

LINE = {"recon:L-1001", "line:L-1001"}
EVENT = "e0000000-0000-4000-8000-000000000001"
LINKED = LINE | {"settlement:" + S_SHORT, "event:" + EVENT, "audit:" + EVENT}
POLICY = {"doc:shared/payment-matching#short-payments"}
CASES = [
    ("Why is settlement cost higher for bank line L-1001?", LINE, LINKED, "12.50"),
    ("Was that a surcharge?", POLICY, POLICY, "fee"),
    ("Focus on that record", LINE, LINKED, "12.50"),
    ("Why is bank line L-1001 unmatched?", LINE, LINKED, "12.50"),
]


def run(adaptive: bool) -> Tuple[List[float], Dict[str, Any]]:
    world = Landscape()
    service = AssistantService(tools=tools(transports=world.transports()))
    if not hasattr(service.llm, "usage_summary"):
        raise RuntimeError("simulation required")
    owner = Caller("acme", "ana", "investigator")
    chat = Conversations(service)
    cid = chat.create(owner)["conversation_id"]
    times, paths = [], []
    success = valid = cited = 0
    store = documents.store()
    with patch.object(store, "search", wraps=store.search) as search:
        for i, (question, required, allowed, phrase) in enumerate(CASES):
            before = len(world.calls)
            search.reset_mock()
            body = Turn(turn_id=uuid4(), text=question, expected_version=i)
            start = perf_counter()
            result = (chat.turn(owner, cid, body, "benchmark") if adaptive else
                      service.ask(AssistantRequest(question, owner.tenant_id, owner.user_id, owner.role)))
            times.append((perf_counter() - start) * 1000)
            path = [call["path"] for call in world.calls[before:]]
            paths.append(path + ["policy"] * search.call_count)
            refs = set(result.get("citations", []))
            success += int(required <= refs <= allowed and phrase in result["answer"].lower())
            cited += len(refs)
            valid += len(refs & allowed)
    return times, dict(success=success, valid=valid, cited=cited, paths=paths, **service.llm.usage_summary())


if __name__ == "__main__":
    logging.disable(logging.INFO)
    timings, metrics = {False: [], True: []}, {}
    for iteration in range(21):
        for mode in (bool(iteration % 2), not iteration % 2):
            elapsed, summary = run(mode)
            if iteration:
                timings[mode].extend(elapsed)
                assert metrics.setdefault(mode, summary) == summary
    for mode, values in timings.items():
        values.sort()
        print(json.dumps(dict(adaptive=mode, **metrics[mode],
                              **{f"p{p}_ms": round(values[ceil(len(values)*p/100)-1], 2) for p in (50, 95)})))
