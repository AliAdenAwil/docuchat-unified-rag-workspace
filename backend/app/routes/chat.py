"""Routes for chat, ingestion, and health check endpoints."""

from fastapi import APIRouter, HTTPException, Query, Header
from backend.app.models.schemas import (
    ChatRequest,
    ChatResponse,
    IngestRequest,
    IngestResponse,
    StatsResponse,
    IndexedDocumentsResponse,
    IndexedDocumentPreview,
)
from backend.app.services.rag import rag_service
from backend.app.services.vector_store import vector_store
from backend.app.services.ingestion import ingestion_service
from backend.app.services.llm import llm_service
from backend.app.services.rest_service import rest_service
from backend.app.config import LLM_PROVIDER
from backend.app.services.history_service import history_service
from backend.app.services.retention_service import retention_service

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    """Chat endpoint — accepts messages and returns assistant response."""
    try:
        retention_service.enforce_for_user(x_docuchat_user_id)
        if not request.messages:
            raise HTTPException(status_code=400, detail="At least one message required")
        user_message = None
        for msg in reversed(request.messages):
            if msg.role == "user":
                user_message = msg.content
                break
        if not user_message:
            raise HTTPException(status_code=400, detail="No user message found")

        conversation = None
        if request.save_history:
            conversation = history_service.ensure_conversation(
                conversation_id=request.conversation_id,
                title=request.title or user_message[:80],
                user_id=x_docuchat_user_id,
            )
            user_record = history_service.add_message(conversation["id"], "user", user_message, user_id=x_docuchat_user_id)

        # Optional REST augmentation — fetch live API data and inject as extra context
        rest_context: str | None = None
        if request.augment_rest:
            try:
                rest_result = rest_service.chat(
                    [{"role": m.role, "content": m.content} for m in request.messages]
                )
                if rest_result.response and not rest_result.error:
                    rest_context = rest_result.response
            except Exception:
                pass  # augmentation failure is non-fatal; answer from docs alone

        response_text = rag_service.answer(
            query=user_message,
            conversation_history=[{"role": m.role, "content": m.content} for m in request.messages[:-1]],
            user_id=x_docuchat_user_id,
            extra_context=rest_context,
        )
        sources = rag_service.get_sources(
            query=user_message,
            conversation_history=[{"role": m.role, "content": m.content} for m in request.messages[:-1]],
            user_id=x_docuchat_user_id,
            extra_context=rest_context,
        )

        assistant_record = None
        if request.save_history and conversation:
            try:
                assistant_record = history_service.add_message(
                    conversation["id"],
                    "assistant",
                    response_text,
                    user_id=x_docuchat_user_id,
                    context_sources=sources,
                )
            except TypeError:
                assistant_record = history_service.add_message(
                    conversation["id"],
                    "assistant",
                    response_text,
                    user_id=x_docuchat_user_id,
                )

        retention_service.enforce_for_user(x_docuchat_user_id)

        return ChatResponse(
            role="assistant",
            content=response_text,
            conversation_id=conversation["id"] if conversation else request.conversation_id,
            user_message_id=user_record["id"] if request.save_history and conversation else None,
            assistant_message_id=assistant_record["id"] if assistant_record else None,
            sources=sources,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ingest", response_model=IngestResponse)
async def ingest(request: IngestRequest, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    """Document ingestion endpoint."""
    try:
        retention_service.enforce_for_user(x_docuchat_user_id)
        if request.content and request.content.strip():
            result = ingestion_service.ingest_content(request.content, title=request.title, user_id=x_docuchat_user_id)
        elif request.url and request.url.startswith(("http://", "https://")):
            result = ingestion_service.ingest_source(request.url, title=request.title, user_id=x_docuchat_user_id)
        elif request.url:
            result = ingestion_service.ingest_text(text=request.url, source=request.title or "user_input", user_id=x_docuchat_user_id)
        else:
            raise HTTPException(status_code=400, detail="Provide either content or a URL")
        if result["status"] == "error":
            raise HTTPException(status_code=400, detail=result["message"])
        retention_service.enforce_for_user(x_docuchat_user_id)
        return IngestResponse(
            message="Documents ingested successfully",
            pages_scraped=1,
            chunks_stored=result["chunks_created"],
            source_type=result.get("source_type"),
            source_title=result.get("source_title"),
        )
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/health")
async def health_check(x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    """Health check endpoint."""
    try:
        retention_service.enforce_for_user(x_docuchat_user_id)
        llm_healthy = llm_service.health()
        stats = vector_store.get_stats(user_id=x_docuchat_user_id)
        return {
            "status": "healthy" if llm_healthy else "degraded",
            "llm_provider": LLM_PROVIDER,
            "llm": "online" if llm_healthy else "offline",
            "vector_store": "online",
            "messages": f"All systems operational. {stats['document_count']} documents indexed."
        }
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}


@router.get("/stats", response_model=StatsResponse)
async def get_stats(x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    """Get statistics about the vector store."""
    try:
        retention_service.enforce_for_user(x_docuchat_user_id)
        stats = vector_store.get_stats(user_id=x_docuchat_user_id)
        return StatsResponse(documents_in_store=stats["document_count"], collection=stats["collection_name"])
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/index/documents", response_model=IndexedDocumentsResponse)
async def list_indexed_documents(
    limit: int = Query(default=20, ge=1, le=200),
    source_contains: str | None = Query(default=None),
    x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id"),
):
    """Preview indexed document chunks to inspect ingestion results."""
    try:
        retention_service.enforce_for_user(x_docuchat_user_id)
        documents = vector_store.list_documents(limit=limit, source_contains=source_contains, user_id=x_docuchat_user_id)
        return IndexedDocumentsResponse(
            total=len(documents),
            documents=[IndexedDocumentPreview(**item) for item in documents],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/index/documents")
async def reset_indexed_documents(x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    """Delete all indexed document chunks from the vector store."""
    try:
        before = vector_store.get_stats(user_id=x_docuchat_user_id)["document_count"]
        vector_store.delete_all(user_id=x_docuchat_user_id)
        after = vector_store.get_stats(user_id=x_docuchat_user_id)["document_count"]
        return {"deleted": True, "documents_before": before, "documents_after": after}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/reset")
async def reset_all_data(x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    """Delete both indexed documents and saved chat history."""
    try:
        index_before = vector_store.get_stats(user_id=x_docuchat_user_id)["document_count"]
        vector_store.delete_all(user_id=x_docuchat_user_id)
        index_after = vector_store.get_stats(user_id=x_docuchat_user_id)["document_count"]
        history_result = history_service.clear_user(x_docuchat_user_id)
        return {
            "deleted": True,
            "index_documents_before": index_before,
            "index_documents_after": index_after,
            **history_result,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
