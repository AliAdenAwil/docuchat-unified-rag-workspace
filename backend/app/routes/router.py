"""Route classification endpoint."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app.services.router_service import router_service

router = APIRouter(prefix="/api/v1", tags=["router"])


class RouteRequest(BaseModel):
    prompt: str


class RouteResponse(BaseModel):
    route: str
    confidence: float
    reason: str
    augment: str | None = None


@router.post("/route", response_model=RouteResponse)
async def classify_route(request: RouteRequest):
    """Classify a prompt into a route (chat/sql/rest/ingest) with a confidence score."""
    try:
        result = router_service.classify(request.prompt)
        return RouteResponse(
            route=result.route,
            confidence=result.confidence,
            reason=result.reason,
            augment=result.augment,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
