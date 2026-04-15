"""Seed starter data for easier local testing."""

from __future__ import annotations

import re

from backend.app.config import STARTER_DOCS_SEED_ENABLED
from backend.app.services.vector_store import vector_store


class BootstrapService:
    STARTER_DOCS = [
        {
            "source": "starter/getting-started",
            "content": (
                "DocuChat is a single-page document chat workspace with a unified prompt that automatically "
                "routes to the right backend depending on your question. "
                "Use /chat to ask questions grounded in your indexed documents — the app retrieves relevant "
                "chunks from the vector store and generates an answer based only on that content. "
                "Use /sql to run natural-language queries against the built-in SQL database — the app "
                "translates your question into a SELECT query and returns the results. "
                "Use /rest to call REST API endpoints using natural language — the app selects the right "
                "endpoint and parameters based on your intent. "
                "Use /ingest to add new content by providing a public URL — the app scrapes the page, "
                "chunks the text, and stores it in the vector store so it becomes available for /chat queries. "
                "If you omit the prefix the app auto-routes based on the shape of your question."
            ),
        },
        {
            "source": "starter/retention-policy",
            "content": (
                "DocuChat enforces automatic data retention to keep storage bounded per user. "
                "Each user can have at most MAX_CONVERSATIONS_PER_USER saved conversations; older ones are "
                "pruned automatically when the limit is exceeded. "
                "Each user can have at most MAX_DOCUMENTS_PER_USER indexed document chunks in the vector store; "
                "the oldest chunks are removed when the cap is hit. "
                "Users who have not made any request within USER_INACTIVITY_DAYS days are considered inactive "
                "and their conversation history and indexed documents are purged automatically. "
                "Retention is enforced on every API request — no manual cleanup is needed. "
                "You can also reset your own data at any time using the reset endpoints: "
                "DELETE /api/v1/history/reset clears conversation history, "
                "DELETE /api/index/documents removes all your indexed chunks, "
                "and DELETE /api/reset does both at once."
            ),
        },
        {
            "source": "starter/testing-dataset",
            "content": (
                "DocuChat ships with starter SQL tables and seed rows for local testing. "
                "The users table contains three rows: Ava Carter (ava@example.com), "
                "Noah Kim (noah@example.com), and Mia Singh (mia@example.com). "
                "The products table contains three rows: Notebook Pro at $1299 in the laptops category, "
                "Noise-Cancel Headphones at $249 in the audio category, and 4K Monitor at $399 in displays. "
                "The orders table links users to products with quantity and status: "
                "order 1 — Ava bought Noise-Cancel Headphones (qty 1, shipped), "
                "order 2 — Noah bought Notebook Pro (qty 1, processing), "
                "order 3 — Mia bought 4K Monitor (qty 2, delivered). "
                "You can ask questions like 'show me all orders with user and product names', "
                "'how many orders does each user have', or 'what is the total revenue' to explore the data."
            ),
        },
    ]

    def _safe_user_token(self, user_id: str) -> str:
        cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", user_id or "anonymous")
        return cleaned[:48] or "anonymous"

    def ensure_user_starter_docs(self, user_id: str = "anonymous") -> int:
        if not STARTER_DOCS_SEED_ENABLED:
            return 0

        stats = vector_store.get_stats(user_id=user_id)
        if stats.get("document_count", 0) > 0:
            return 0

        user_token = self._safe_user_token(user_id)
        ids = [f"starter_{user_token}_{index}" for index in range(len(self.STARTER_DOCS))]
        documents = [doc["content"] for doc in self.STARTER_DOCS]
        metadatas = [
            {
                "source": doc["source"],
                "user_id": user_id,
                "doc_id": "starter-kit",
                "chunk_index": index,
                "total_chunks": len(self.STARTER_DOCS),
            }
            for index, doc in enumerate(self.STARTER_DOCS)
        ]
        vector_store.add_documents(documents=documents, metadatas=metadatas, ids=ids)
        return len(documents)


bootstrap_service = BootstrapService()
