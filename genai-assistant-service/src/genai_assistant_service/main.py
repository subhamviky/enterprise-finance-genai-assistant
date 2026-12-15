"""genai-assistant-service - FastAPI entry point (scaffolded by P0, completed by hand)."""
import logging
import os

from fastapi import FastAPI

from . import correlation
from .routers.api import router
from .services.assistant import AssistantService

logger = logging.getLogger("genai_assistant_service")


def build_app(assistant: AssistantService) -> FastAPI:
    app = FastAPI(title="genai-assistant-service")
    app.state.assistant = assistant
    correlation.install(app, "genai-assistant-service")
    app.include_router(router)
    if os.getenv("GENAI_ADAPTIVE", "false").lower() == "true":
        from .routers.conversations import router as conversation_router
        from .services.conversations import Conversations
        app.state.conversations = Conversations(assistant)
        app.include_router(conversation_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Liveness probe used by the container HEALTHCHECK and the platform."""
        return {"status": "UP", "service": "genai-assistant-service"}

    return app


app = build_app(AssistantService())
