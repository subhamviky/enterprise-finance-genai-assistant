"""Write the service's OpenAPI documents, as the app itself produces them.

    api/openapi.json            the default surface
    api/openapi.adaptive.json   with GENAI_ADAPTIVE=true: adds the conversation API
                                (needs the adaptive extra: poetry install -E adaptive)

    python scripts/export_openapi.py            # rewrite the files
    python scripts/export_openapi.py --check    # exit 1 if a committed file is out of date

tests/test_api_contract.py fails while a committed file differs from the app's document.
Offline: building the app opens no connection.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FILES = {"openapi.json": False, "openapi.adaptive.json": True}


def document(adaptive: bool) -> str:
    from genai_assistant_service.main import build_app
    from genai_assistant_service.services.assistant import AssistantService
    before = os.environ.get("GENAI_ADAPTIVE")
    os.environ["GENAI_ADAPTIVE"] = "true" if adaptive else "false"
    try:
        app = build_app(AssistantService())
    finally:
        if before is None:
            os.environ.pop("GENAI_ADAPTIVE")
        else:
            os.environ["GENAI_ADAPTIVE"] = before
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    stale = []
    for name, adaptive in FILES.items():
        out = ROOT / "api" / name
        if adaptive and importlib.util.find_spec("e2a_orchestration") is None:
            print(f"api/{name}: skipped (needs the adaptive extra: poetry install -E adaptive)")
            continue
        text = document(adaptive)
        if "--check" in sys.argv[1:]:
            current = out.read_text(encoding="utf-8") if out.exists() else ""
            print(f"api/{name} is {'up to date' if current == text else 'out of date'}")
            stale += [name] if current != text else []
        else:
            out.parent.mkdir(exist_ok=True)
            out.write_text(text, encoding="utf-8")
            print(f"wrote api/{name}")
    sys.exit(1 if stale else 0)
