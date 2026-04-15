"""Main FastAPI application."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import CORS_ORIGINS, APP_HOST, APP_PORT
from backend.app.routes.chat import router as chat_router
from backend.app.routes.sql import router as sql_router
from backend.app.routes.rest import router as rest_router
from backend.app.routes.history import router as history_router
from backend.app.routes.router import router as router_router

app = FastAPI(
    title="Document Chat API",
    description="RAG-based document Q&A with open-source LLMs",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)
app.include_router(sql_router)
app.include_router(rest_router)
app.include_router(history_router)
app.include_router(router_router)


@app.get("/")
async def root():
    """Root endpoint — API information."""
    return {
        "name": "Document Chat API",
        "version": "1.0.0",
        "description": "Retrieval-Augmented Generation (RAG) chatbot with open-source LLMs",
        "ui": "http://localhost:3000",
        "endpoints": {
            "chat": "/api/chat",
            "ingest": "/api/ingest",
            "health": "/api/health",
            "stats": "/api/stats",
            "sql": "/api/v1/sql/chat",
            "rest": "/api/v1/rest/chat",
            "history": "/api/v1/history",
        }
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=APP_HOST, port=APP_PORT)
