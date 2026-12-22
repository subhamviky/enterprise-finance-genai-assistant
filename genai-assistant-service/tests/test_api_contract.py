"""The published API contract: api/openapi.json (default) and api/openapi.adaptive.json
(GENAI_ADAPTIVE=true) are the app's own documents, and every example in api/examples.json is a
request the app's routes accept (parameters and body), checked without running a handler. The
showcase's API request builder reads these files. The adaptive document needs the adaptive extra
(e2a-orchestration); without it, its checks are skipped and say why.
"""
import json
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from pydantic import TypeAdapter

from genai_assistant_service.main import build_app
from genai_assistant_service.services.assistant import AssistantService

ROOT = Path(__file__).resolve().parents[1]
DOCS = {name: json.loads((ROOT / "api" / f).read_text(encoding="utf-8"))
        for name, f in (("default", "openapi.json"), ("adaptive", "openapi.adaptive.json"))}
EXAMPLES = json.loads((ROOT / "api" / "examples.json").read_text(encoding="utf-8"))["examples"]


def api_routes(routes):
    """Every APIRoute, also inside included routers (FastAPI 0.16x keeps those as their own router)."""
    for r in routes:
        if isinstance(r, APIRoute):
            yield r
        elif hasattr(r, "original_router"):
            yield from api_routes(r.original_router.routes)


def app_for(document, monkeypatch):
    if document == "adaptive":
        pytest.importorskip("e2a_orchestration", reason="the adaptive document needs the adaptive extra")
    monkeypatch.setenv("GENAI_ADAPTIVE", "true" if document == "adaptive" else "false")
    return build_app(AssistantService())


@pytest.mark.parametrize("document", list(DOCS))
def test_the_committed_document_is_the_apps_own(document, monkeypatch):
    app = app_for(document, monkeypatch)
    assert DOCS[document] == json.loads(json.dumps(app.openapi())), "run: python scripts/export_openapi.py"
    found = {(m.lower(), r.path) for r in api_routes(app.routes) if r.include_in_schema for m in r.methods}
    assert found == {(m, p) for p, ops in DOCS[document]["paths"].items() for m in ops}


def test_the_adaptive_document_only_adds_the_conversation_api():
    default, adaptive = DOCS["default"]["paths"], DOCS["adaptive"]["paths"]
    assert set(default) <= set(adaptive)
    assert all(p.startswith("/api/v1/conversations") for p in set(adaptive) - set(default))


def test_examples_have_unique_ids():
    ids = [e["id"] for e in EXAMPLES]
    assert len(ids) == len(set(ids)) and ids
    assert all(e.get("title") and e.get("summary") for e in EXAMPLES)


@pytest.mark.parametrize("example", EXAMPLES, ids=[e["id"] for e in EXAMPLES])
def test_each_example_is_a_request_the_route_accepts(example, monkeypatch):
    document = example.get("document", "default")
    method, path = example["operation"].split(" ", 1)
    method = method.lower()
    op = DOCS[document]["paths"][path][method]
    params = {(p["in"], p["name"]): p for p in op.get("parameters", [])}
    given = {("path", k) for k in example.get("path", {})} | {("query", k) for k in example.get("query", {})} \
        | {("header", k.lower()) for k in example.get("headers", {})}
    assert given <= set(params), given - set(params)
    assert not [k for k, p in params.items() if p.get("required") and k not in given]
    route = next(r for r in api_routes(app_for(document, monkeypatch).routes)
                 if r.path == path and method.upper() in r.methods)
    if "body" in example:
        assert route.body_field is not None, "the route takes no body"
        TypeAdapter(route.body_field.field_info.annotation).validate_python(example["body"])
    else:
        assert "requestBody" not in op or not op["requestBody"].get("required"), "the route needs a body"


def test_every_documented_body_has_an_example():
    with_body = {f"{m.upper()} {p}" for doc in DOCS.values() for p, ops in doc["paths"].items()
                 for m, op in ops.items() if "requestBody" in op}
    assert with_body <= {e["operation"] for e in EXAMPLES}
