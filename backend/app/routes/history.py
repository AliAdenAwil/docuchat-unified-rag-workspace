"""History API routes for conversations, messages, feedback, and attachments."""

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, Header

from backend.app.models.schemas import (
    AttachmentResponse,
    ConversationCreateRequest,
    ConversationListResponse,
    ConversationResponse,
    ConversationUpdateRequest,
    FeedbackCreateRequest,
    FeedbackResponse,
    HistoryMessageCreateRequest,
    HistoryMessageResponse,
    HistoryMessageUpdateRequest,
)
from backend.app.services.history_service import history_service
from backend.app.services.retention_service import retention_service

router = APIRouter(prefix="/api/v1/history", tags=["history"])


@router.post("/conversations", response_model=ConversationResponse)
async def create_conversation(request: ConversationCreateRequest, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    return ConversationResponse(**history_service.create_conversation(title=request.title, user_id=x_docuchat_user_id))


@router.patch("/conversations/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(conversation_id: str, request: ConversationUpdateRequest, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    conversation = history_service.update_conversation(conversation_id, request.title, user_id=x_docuchat_user_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return ConversationResponse(**conversation)


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    return ConversationListResponse(
        conversations=[ConversationResponse(**conversation) for conversation in history_service.list_conversations(user_id=x_docuchat_user_id)]
    )


@router.get("/conversations/{conversation_id}", response_model=dict)
async def get_conversation(conversation_id: str, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    conversation = history_service.get_conversation(conversation_id, user_id=x_docuchat_user_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    deleted = history_service.delete_conversation(conversation_id, user_id=x_docuchat_user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"deleted": True}


@router.post("/messages", response_model=HistoryMessageResponse)
async def create_message(request: HistoryMessageCreateRequest, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    conversation = history_service.ensure_conversation(request.conversation_id, user_id=x_docuchat_user_id)
    if request.context_sources:
        message = history_service.add_message(
            conversation["id"],
            request.role,
            request.content,
            user_id=x_docuchat_user_id,
            context_sources=[source.model_dump() for source in request.context_sources],
        )
    else:
        message = history_service.add_message(conversation["id"], request.role, request.content, user_id=x_docuchat_user_id)
    return HistoryMessageResponse(**message)


@router.patch("/messages/{message_id}", response_model=HistoryMessageResponse)
async def update_message(message_id: str, request: HistoryMessageUpdateRequest, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    message = history_service.update_message(message_id, request.content, user_id=x_docuchat_user_id)
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")
    return HistoryMessageResponse(**message)


@router.delete("/messages/{message_id}")
async def delete_message(message_id: str, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    deleted = history_service.delete_message(message_id, user_id=x_docuchat_user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Message not found")
    return {"deleted": True}


@router.post("/feedback", response_model=FeedbackResponse)
async def create_feedback(request: FeedbackCreateRequest, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    feedback = history_service.add_feedback(request.message_id, request.rating, request.comment, user_id=x_docuchat_user_id)
    return FeedbackResponse(**feedback)


@router.get("/feedback/{message_id}", response_model=list[FeedbackResponse])
async def get_feedback(message_id: str, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    return [FeedbackResponse(**item) for item in history_service.get_feedback(message_id, user_id=x_docuchat_user_id)]


@router.post("/attachments", response_model=AttachmentResponse)
async def upload_attachment(message_id: str = Form(...), file: UploadFile = File(...), x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    attachment = history_service.save_attachment(
        message_id=message_id,
        filename=file.filename or "upload.bin",
        mime_type=file.content_type,
        data=await file.read(),
        user_id=x_docuchat_user_id,
    )
    return AttachmentResponse(**attachment)


@router.get("/attachments/{message_id}", response_model=list[AttachmentResponse])
async def list_attachments(message_id: str, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    retention_service.enforce_for_user(x_docuchat_user_id)
    return [AttachmentResponse(**item) for item in history_service.list_attachments(message_id, user_id=x_docuchat_user_id)]


@router.delete("/reset")
async def reset_history(x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    """Delete all history data including messages, feedback, and attachment metadata/files."""
    return {"deleted": True, **history_service.clear_user(x_docuchat_user_id)}
