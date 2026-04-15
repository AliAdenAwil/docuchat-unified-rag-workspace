"""SQL service routes."""

from fastapi import APIRouter, HTTPException, Header

from backend.app.models.schemas import SQLChatRequest, SQLChatResponse
from backend.app.services.retention_service import retention_service
from backend.app.services.sql_service import sql_service

router = APIRouter(prefix="/api/v1/sql", tags=["sql"])


@router.post("/chat", response_model=SQLChatResponse)
async def chat(request: SQLChatRequest, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    try:
        retention_service.enforce_for_user(x_docuchat_user_id)
        result = sql_service.chat([{"role": msg.role, "content": msg.content} for msg in request.messages])
        return SQLChatResponse(
            response=result.response,
            sql=result.sql,
            rows=result.rows,
            error=result.error,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
