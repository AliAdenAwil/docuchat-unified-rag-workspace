"""Retrieval-Augmented Generation (RAG) service."""

from backend.app.services.vector_store import vector_store
from backend.app.services.llm import llm_service


class RAGService:
    def __init__(self, top_k: int = 5) -> None:
        self.top_k = top_k

    def _condense_query(self, query: str, conversation_history: list[dict]) -> str:
        """Rewrite a follow-up question into a standalone search query using conversation context."""
        prior = [m for m in conversation_history if m.get("role") in ("user", "assistant")]
        if not prior:
            return query
        history_text = "\n".join(
            f"{m['role'].capitalize()}: {m['content']}" for m in prior[-4:]
        )
        condensation_messages = [
            {
                "role": "system",
                "content": (
                    "Given the conversation history below and a follow-up question, "
                    "rewrite the follow-up question as a concise standalone search query "
                    "that includes all necessary context. Return only the rewritten query, "
                    "no explanation.\n\nConversation history:\n" + history_text
                ),
            },
            {"role": "user", "content": f"Follow-up question: {query}"},
        ]
        try:
            condensed = llm_service.chat(condensation_messages).strip()
            return condensed if condensed else query
        except Exception:
            return query

    def retrieve(self, query: str, user_id: str = "anonymous") -> list[dict]:
        """Retrieve relevant documents for a query."""
        results = vector_store.query(query, n_results=self.top_k, user_id=user_id)
        if not results["documents"] or not results["documents"][0]:
            return []
        documents = []
        for doc, metadata, distance in zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0]
        ):
            documents.append({
                "content": doc,
                "metadata": metadata,
                "similarity_score": 1 - distance,
            })
        return documents

    def answer_with_context(
        self,
        query: str,
        conversation_history: list[dict] = None,
        user_id: str = "anonymous",
        extra_context: str | None = None,
    ) -> dict:
        documents = self.get_sources(query, conversation_history, user_id=user_id, extra_context=extra_context)
        history = conversation_history or []
        messages = list(history)
        system_prompt = self._build_system_prompt(documents, extra_context)
        messages.append({"role": "user", "content": query})
        if not messages or messages[0]["role"] != "system":
            messages.insert(0, {"role": "system", "content": system_prompt})
        response = llm_service.chat(messages)
        return {
            "content": response,
            "sources": documents,
        }

    def _build_system_prompt(self, documents: list[dict], extra_context: str | None) -> str:
        system_prompt = (
            "You are a helpful assistant. Use only provided context for factual claims. "
            "If context is missing or insufficient, explicitly say you do not have enough indexed information."
        )
        context_parts = []
        if documents:
            context_parts.append("\n\n".join(doc["content"] for doc in documents))
        if extra_context:
            context_parts.append(f"[Live API data]\n{extra_context}")
        if context_parts:
            system_prompt += "\n\nContext:\n" + "\n\n---\n\n".join(context_parts)
        return system_prompt

    def get_sources(
        self,
        query: str,
        conversation_history: list[dict] = None,
        user_id: str = "anonymous",
        extra_context: str | None = None,
    ) -> list[dict]:
        history = conversation_history or []
        search_query = self._condense_query(query, history) if history else query
        documents = self.retrieve(search_query, user_id=user_id)
        return [
            {
                "source": doc.get("metadata", {}).get("source"),
                "doc_id": doc.get("metadata", {}).get("doc_id"),
                "chunk_index": doc.get("metadata", {}).get("chunk_index"),
                "total_chunks": doc.get("metadata", {}).get("total_chunks"),
                "created_at": doc.get("metadata", {}).get("created_at"),
                "similarity_score": doc.get("similarity_score"),
                "content": doc.get("content"),
            }
            for doc in documents
        ]

    def answer(
        self,
        query: str,
        conversation_history: list[dict] = None,
        user_id: str = "anonymous",
        extra_context: str | None = None,
    ) -> str:
        """Retrieve documents and generate an answer, optionally enriched with extra_context."""
        return self.answer_with_context(query, conversation_history, user_id=user_id, extra_context=extra_context)["content"]


rag_service = RAGService()
