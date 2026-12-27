import asyncio
import json
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from groq import AsyncGroq
from sqlalchemy.orm import Session, joinedload

from app.agent.graph import run_genie_turn
from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.config import get_settings
from app.database import SessionLocal, get_db, utcnow
from app.models.agent import Conversation, Message
from app.schemas.agent import ChatRequest, ConversationOut, MessageOut

router = APIRouter(prefix="/api", tags=["agent"])


def _serialize_conversation(conv: Conversation) -> ConversationOut:
    return ConversationOut(
        id=conv.id,
        title=conv.title,
        agent_state=conv.agent_state or {},
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                tool_calls=m.tool_calls,
                meta=m.meta,
                latency_ms=m.latency_ms,
                created_at=m.created_at,
            )
            for m in conv.messages
        ],
    )


@router.get("/conversations", response_model=List[ConversationOut])
def list_conversations(auth: AuthenticatedContext = Depends(get_current_auth), db: Session = Depends(get_db)):
    convs = (
        db.query(Conversation)
        .options(joinedload(Conversation.messages))
        .filter(Conversation.user_id == auth.user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(20)
        .all()
    )
    return [_serialize_conversation(c) for c in convs]


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(
    conversation_id: str,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    conv = (
        db.query(Conversation)
        .options(joinedload(Conversation.messages))
        .filter(Conversation.id == conversation_id, Conversation.user_id == auth.user.id)
        .first()
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return _serialize_conversation(conv)


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    conv = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.user_id == auth.user.id)
        .first()
    )
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    db.delete(conv)
    db.commit()
    return {"success": True}


@router.post("/chat")
async def chat_stream(
    req: ChatRequest,
    request: Request,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    """SSE streaming chat endpoint backed by the Genie LangGraph + MCP Client Bridge."""
    if req.conversation_id:
        conv = (
            db.query(Conversation)
            .options(joinedload(Conversation.messages))
            .filter(Conversation.id == req.conversation_id, Conversation.user_id == auth.user.id)
            .first()
        )
        if conv is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    else:
        title = req.message.strip()[:60] or "New Genie Order"
        conv = Conversation(user_id=auth.user.id, title=title, agent_state={})
        db.add(conv)
        db.commit()
        db.refresh(conv)

    user_msg = Message(conversation_id=conv.id, role="user", content=req.message.strip())
    db.add(user_msg)
    conv.updated_at = utcnow()
    db.commit()

    history = [{"role": m.role, "content": m.content} for m in conv.messages[:-1]]
    conv_id = conv.id
    conv_state = dict(conv.agent_state or {})
    user_id = auth.user.id
    raw_token = auth.raw_token
    target_srv = getattr(request.app.state, "mcp_server", None)
    target_asgi = getattr(request.app.state, "mcp_asgi_app", None)

    async def event_stream():
        queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()

        async def on_event(ev_name: str, data: dict):
            await queue.put((ev_name, data))

        async def worker():
            try:
                with SessionLocal() as wdb:
                    from app.models.user import User

                    wuser = wdb.query(User).options(joinedload(User.profile)).filter(User.id == user_id).first()
                    result = await run_genie_turn(
                        db=wdb,
                        user=wuser,
                        profile=wuser.profile,
                        bearer_token=raw_token,
                        user_message=req.message.strip(),
                        history=history,
                        raw_session_state=conv_state,
                        on_event=on_event,
                        target_mcp_server=target_srv,
                        target_mcp_asgi=target_asgi,
                    )
                    wconv = wdb.get(Conversation, conv_id)
                    assistant_msg = Message(
                        conversation_id=conv_id,
                        role="assistant",
                        content=result["reply"],
                        tool_calls=result["tool_traces"],
                        meta=result["usage"],
                        latency_ms=result["latency_ms"],
                    )
                    wdb.add(assistant_msg)
                    wconv.agent_state = result["session_state"]
                    wconv.updated_at = utcnow()
                    wdb.commit()
                    wdb.refresh(assistant_msg)

                    await queue.put(
                        (
                            "done",
                            {
                                "conversation_id": conv_id,
                                "message_id": assistant_msg.id,
                                "reply": result["reply"],
                                "tool_calls": result["tool_traces"],
                                "cart": result["cart"],
                                "usage": result["usage"],
                                "latency_ms": result["latency_ms"],
                                "session_state": result["session_state"],
                            },
                        )
                    )
            except Exception as exc:
                await queue.put(("error", {"error": str(exc)}))
            finally:
                await queue.put(("__eof__", {}))

        task = asyncio.create_task(worker())
        yield f"event: session\ndata: {json.dumps({'conversation_id': conv_id})}\n\n"
        try:
            while True:
                ev_name, payload = await queue.get()
                if ev_name == "__eof__":
                    break
                yield f"event: {ev_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@router.post("/chat/sync")
async def chat_sync(
    req: ChatRequest,
    request: Request,
    auth: AuthenticatedContext = Depends(get_current_auth),
    db: Session = Depends(get_db),
):
    """Non-streaming chat endpoint for programmatic testing and eval verification."""
    if req.conversation_id:
        conv = (
            db.query(Conversation)
            .options(joinedload(Conversation.messages))
            .filter(Conversation.id == req.conversation_id, Conversation.user_id == auth.user.id)
            .first()
        )
        if conv is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    else:
        conv = Conversation(user_id=auth.user.id, title=req.message.strip()[:60] or "New Genie Order", agent_state={})
        db.add(conv)
        db.commit()
        db.refresh(conv)

    user_msg = Message(conversation_id=conv.id, role="user", content=req.message.strip())
    db.add(user_msg)
    conv.updated_at = utcnow()
    db.commit()

    history = [{"role": m.role, "content": m.content} for m in conv.messages[:-1]]
    result = await run_genie_turn(
        db=db,
        user=auth.user,
        profile=auth.profile,
        bearer_token=auth.raw_token,
        user_message=req.message.strip(),
        history=history,
        raw_session_state=dict(conv.agent_state or {}),
        target_mcp_server=getattr(request.app.state, "mcp_server", None),
        target_mcp_asgi=getattr(request.app.state, "mcp_asgi_app", None),
    )

    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=result["reply"],
        tool_calls=result["tool_traces"],
        meta=result["usage"],
        latency_ms=result["latency_ms"],
    )
    db.add(assistant_msg)
    conv.agent_state = result["session_state"]
    conv.updated_at = utcnow()
    db.commit()
    db.refresh(assistant_msg)

    return {
        "conversation_id": conv.id,
        "message_id": assistant_msg.id,
        **result,
    }


@router.post("/voice/transcribe")
async def transcribe_voice(
    audio: UploadFile = File(...),
    auth: AuthenticatedContext = Depends(get_current_auth),
):
    """Bonus feature: Voice-to-text transcription (English/Hinglish) via Groq Whisper."""
    settings = get_settings()
    if not settings.groq_api_key:
        raise HTTPException(status_code=503, detail="GROQ_API_KEY not configured for speech transcription.")
    data = await audio.read()
    if not data or len(data) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Audio file must be between 1 byte and 10 MB.")

    client = AsyncGroq(api_key=settings.groq_api_key)
    transcription = await client.audio.transcriptions.create(
        file=(audio.filename or "voice.webm", data),
        model="whisper-large-v3-turbo",
        response_format="json",
    )
    text = getattr(transcription, "text", "") or ""
    return {"text": text.strip()}
