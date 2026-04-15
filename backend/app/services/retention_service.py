"""Retention orchestration for per-user limits and inactive-user cleanup."""

from __future__ import annotations

from datetime import datetime, timedelta
from threading import Lock

from backend.app.config import (
    MAX_CONVERSATIONS_PER_USER,
    MAX_DOCUMENTS_PER_USER,
    USER_INACTIVITY_DAYS,
)
from backend.app.services.bootstrap_service import bootstrap_service
from backend.app.services.history_service import history_service
from backend.app.services.vector_store import vector_store


class RetentionService:
    def __init__(self) -> None:
        self._purge_lock = Lock()
        self._last_purge_run: datetime | None = None
        self._purge_interval = timedelta(minutes=5)

    def enforce_for_user(self, user_id: str) -> dict:
        """Apply per-user retention and occasionally purge inactive users."""
        summary = {
            "conversations_pruned": 0,
            "documents_pruned": 0,
            "inactive_users_purged": 0,
        }
        if not user_id:
            return summary

        try:
            bootstrap_service.ensure_user_starter_docs(user_id)
            history_service.touch_user(user_id)
            convo_result = history_service.prune_conversations(
                user_id=user_id,
                max_keep=MAX_CONVERSATIONS_PER_USER,
            )
            summary["conversations_pruned"] = convo_result.get("conversations_deleted", 0)
            summary["documents_pruned"] = vector_store.prune_documents(
                user_id=user_id,
                max_keep=MAX_DOCUMENTS_PER_USER,
            )
            summary["inactive_users_purged"] = self._purge_inactive_users_if_due()
        except Exception:
            # Retention should never fail the user-facing request path.
            return summary

        return summary

    def _purge_inactive_users_if_due(self) -> int:
        now = datetime.utcnow()
        with self._purge_lock:
            if self._last_purge_run and now - self._last_purge_run < self._purge_interval:
                return 0
            self._last_purge_run = now

        purged = 0
        inactive_users = history_service.get_inactive_users(USER_INACTIVITY_DAYS)
        for inactive_user_id in inactive_users:
            history_service.clear_user(inactive_user_id)
            vector_store.delete_all(user_id=inactive_user_id)
            history_service.remove_user_activity(inactive_user_id)
            purged += 1
        return purged


retention_service = RetentionService()
