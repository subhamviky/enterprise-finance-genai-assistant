"""Opt-in conversation API. The same ingress as /ask supplies the acting principal."""
import os
from uuid import UUID

from e2a.conversation import ConversationConflict
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .api import _call
from .identity import Caller, caller

def authenticated():
    if not os.getenv("E2A_IDENTITY_SOURCE"):
        raise HTTPException(401, "Verified ingress required")


router = APIRouter(prefix="/api/v1/conversations", dependencies=[Depends(authenticated)])


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Turn(Create):
    turn_id: UUID
    expected_version: int = Field(ge=0, strict=True)
    text: str = Field(min_length=1, max_length=4000)


@router.post("")
def create(body: Create, request: Request, who: Caller = Depends(caller)):
    return _call(request.app.state.conversations.create, who)


@router.post("/{conversation_id}/turns")
def turn(conversation_id: UUID, body: Turn, request: Request, who: Caller = Depends(caller)):
    try:
        return _call(request.app.state.conversations.turn, who, conversation_id.hex, body,
                     request.state.correlation_id)
    except ConversationConflict:
        raise HTTPException(409, "Concurrent, duplicate, stale or exhausted conversation")
