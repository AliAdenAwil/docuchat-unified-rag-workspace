"""REST service routes."""

from fastapi import APIRouter, BackgroundTasks, HTTPException, Header

from backend.app.config import API_ROOTS_FILE
from backend.app.models.schemas import RESTChatRequest, RESTChatResponse
from backend.app.services.retention_service import retention_service
from backend.app.services.rest_service import rest_service, _load_endpoints

router = APIRouter(prefix="/api/v1/rest", tags=["rest"])


@router.post("/chat", response_model=RESTChatResponse)
async def chat(request: RESTChatRequest, x_docuchat_user_id: str = Header(default="anonymous", alias="X-DocuChat-User-Id")):
    try:
        retention_service.enforce_for_user(x_docuchat_user_id)
        result = rest_service.chat([{"role": msg.role, "content": msg.content} for msg in request.messages])
        return RESTChatResponse(
            response=result.response,
            endpoint=result.endpoint,
            data=result.data,
            error=result.error,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/endpoints")
async def list_endpoints():
    """Return the active endpoint registry (names + descriptions). Useful for debugging."""
    endpoints = _load_endpoints()
    return {
        "source": "api_roots" if API_ROOTS_FILE else "defaults",
        "count": len(endpoints),
        "endpoints": {
            name: {
                "description": meta.get("description", ""),
                "method": meta.get("method", "GET"),
                "params_required": [p for p in __import__("re").findall(r"\{(\w+)\}", meta.get("url", ""))],
            }
            for name, meta in endpoints.items()
        },
    }


@router.post("/rediscover")
async def rediscover(background_tasks: BackgroundTasks):
    """
    Trigger a re-discovery of endpoints from API_ROOTS_FILE.
    Deletes the cache so the next call to /endpoints or /chat regenerates it.
    Only has effect when API_ROOTS_FILE is configured.
    """
    if not API_ROOTS_FILE:
        return {"status": "skipped", "reason": "API_ROOTS_FILE is not configured"}

    from backend.app.config import REST_ENDPOINTS_CACHE
    import os
    cache_path = (REST_ENDPOINTS_CACHE if os.path.isabs(REST_ENDPOINTS_CACHE)
                  else os.path.join(os.getcwd(), REST_ENDPOINTS_CACHE))
    try:
        if os.path.isfile(cache_path):
            os.remove(cache_path)
    except Exception:
        pass

    # Reload in background so the response returns immediately
    def _reload():
        rest_service.endpoint_metadata = _load_endpoints()

    background_tasks.add_task(_reload)
    return {"status": "queued", "message": "Re-discovery started. New endpoints will be active shortly."}
