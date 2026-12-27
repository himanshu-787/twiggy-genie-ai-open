from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: Optional[str] = None
    budget_override: Optional[int] = Field(default=None, ge=1)


class ToolTraceEvent(BaseModel):
    tool_name: str
    arguments: Dict[str, Any]
    status: str  # ok | blocked | error
    summary: str
    duration_ms: int
    output_preview: Optional[Dict[str, Any]] = None


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    tool_calls: Optional[List[Dict[str, Any]]] = None
    meta: Optional[Dict[str, Any]] = None
    latency_ms: Optional[int] = None
    created_at: datetime


class ConversationOut(BaseModel):
    id: str
    title: str
    agent_state: Dict[str, Any]
    created_at: datetime
    updated_at: datetime
    messages: List[MessageOut] = Field(default_factory=list)
