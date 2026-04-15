"""SQLite-backed message history service."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
import json
import shutil
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from backend.app.config import HISTORY_ATTACHMENTS_DIR, HISTORY_DB_URL


class Base(DeclarativeBase):
    pass


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(128), index=True, default="anonymous")
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    messages = relationship("MessageRecord", back_populates="conversation", cascade="all, delete-orphan")


class MessageRecord(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(32))
    content: Mapped[str] = mapped_column(Text)
    context_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    conversation = relationship("Conversation", back_populates="messages")
    feedback = relationship("FeedbackRecord", back_populates="message", cascade="all, delete-orphan")
    attachments = relationship("AttachmentRecord", back_populates="message", cascade="all, delete-orphan")


class FeedbackRecord(Base):
    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(36), ForeignKey("messages.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    message = relationship("MessageRecord", back_populates="feedback")


class AttachmentRecord(Base):
    __tablename__ = "attachments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(36), ForeignKey("messages.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    file_path: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    message = relationship("MessageRecord", back_populates="attachments")


class UserActivity(Base):
    __tablename__ = "user_activity"

    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class HistoryService:
    def __init__(self) -> None:
        db_url = HISTORY_DB_URL
        connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
        self.engine = create_engine(db_url, future=True, connect_args=connect_args)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False)
        Path(HISTORY_ATTACHMENTS_DIR).mkdir(parents=True, exist_ok=True)
        Base.metadata.create_all(self.engine)
        self._ensure_user_id_column()

    def _ensure_user_id_column(self) -> None:
        inspector = inspect(self.engine)
        columns = {column["name"] for column in inspector.get_columns(Conversation.__tablename__)}
        if "user_id" in columns:
            self._ensure_message_context_column()
            return

        with self.engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {Conversation.__tablename__} ADD COLUMN user_id VARCHAR(128)"))
            connection.execute(text(f"UPDATE {Conversation.__tablename__} SET user_id = 'anonymous' WHERE user_id IS NULL"))
        self._ensure_message_context_column()

    def _ensure_message_context_column(self) -> None:
        inspector = inspect(self.engine)
        columns = {column["name"] for column in inspector.get_columns(MessageRecord.__tablename__)}
        if "context_json" in columns:
            return

        with self.engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {MessageRecord.__tablename__} ADD COLUMN context_json TEXT"))
            connection.execute(text(f"UPDATE {MessageRecord.__tablename__} SET context_json = '[]' WHERE context_json IS NULL OR context_json = ''"))

    @contextmanager
    def session(self):
        db = self.SessionLocal()
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _conversation_payload(self, conversation: Conversation) -> dict:
        return {
            "id": conversation.id,
            "title": conversation.title,
            "created_at": conversation.created_at.isoformat() if conversation.created_at else None,
            "updated_at": conversation.updated_at.isoformat() if conversation.updated_at else None,
        }

    def _message_payload(self, message: MessageRecord) -> dict:
        return {
            "id": message.id,
            "conversation_id": message.conversation_id,
            "role": message.role,
            "content": message.content,
            "created_at": message.created_at.isoformat() if message.created_at else None,
            "context_sources": self._decode_context(message.context_json),
        }

    def _decode_context(self, context_json: str | None) -> list[dict]:
        if not context_json:
            return []
        try:
            payload = json.loads(context_json)
            return payload if isinstance(payload, list) else []
        except Exception:
            return []

    def touch_user(self, user_id: str = "anonymous") -> None:
        with self.session() as db:
            activity = db.get(UserActivity, user_id)
            if not activity:
                activity = UserActivity(user_id=user_id, last_seen=datetime.utcnow())
                db.add(activity)
            else:
                activity.last_seen = datetime.utcnow()

    def get_inactive_users(self, inactivity_days: int) -> list[str]:
        cutoff = datetime.utcnow() - timedelta(days=max(1, inactivity_days))
        with self.session() as db:
            rows = db.query(UserActivity).filter(UserActivity.last_seen < cutoff).all()
            return [row.user_id for row in rows]

    def remove_user_activity(self, user_id: str) -> None:
        with self.session() as db:
            row = db.get(UserActivity, user_id)
            if row:
                db.delete(row)

    def create_conversation(self, title: str | None = None, conversation_id: str | None = None, user_id: str = "anonymous") -> dict:
        with self.session() as db:
            conversation = Conversation(id=conversation_id or str(uuid4()), user_id=user_id, title=title)
            db.add(conversation)
            db.flush()
            return self._conversation_payload(conversation)

    def update_conversation(self, conversation_id: str, title: str | None, user_id: str = "anonymous") -> dict | None:
        with self.session() as db:
            conversation = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).one_or_none()
            if not conversation:
                return None
            conversation.title = title
            conversation.updated_at = datetime.utcnow()
            db.flush()
            return self._conversation_payload(conversation)

    def delete_conversation(self, conversation_id: str, user_id: str = "anonymous") -> bool:
        with self.session() as db:
            conversation = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).one_or_none()
            if not conversation:
                return False

            for message in conversation.messages:
                for attachment in message.attachments:
                    try:
                        Path(attachment.file_path).unlink(missing_ok=True)
                    except Exception:
                        pass
            db.delete(conversation)
            return True

    def list_conversations(self, user_id: str = "anonymous") -> list[dict]:
        with self.session() as db:
            conversations = (
                db.query(Conversation)
                .filter(Conversation.user_id == user_id)
                .order_by(Conversation.updated_at.desc())
                .all()
            )
            return [self._conversation_payload(conversation) for conversation in conversations]

    def get_conversation(self, conversation_id: str, user_id: str = "anonymous") -> dict | None:
        with self.session() as db:
            conversation = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).one_or_none()
            if not conversation:
                return None
            return {
                **self._conversation_payload(conversation),
                "messages": [self._message_payload(message) for message in conversation.messages],
            }

    def ensure_conversation(self, conversation_id: str | None = None, title: str | None = None, user_id: str = "anonymous") -> dict:
        if conversation_id:
            with self.session() as db:
                existing = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).one_or_none()
                if existing:
                    if title and not existing.title:
                        existing.title = title
                    db.flush()
                    return self._conversation_payload(existing)
        return self.create_conversation(title=title, conversation_id=conversation_id, user_id=user_id)

    def add_message(self, conversation_id: str, role: str, content: str, user_id: str = "anonymous", context_sources: list[dict] | None = None) -> dict:
        with self.session() as db:
            conversation = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).one_or_none()
            if not conversation:
                conversation = Conversation(id=conversation_id, user_id=user_id)
                db.add(conversation)
                db.flush()
            message = MessageRecord(
                id=str(uuid4()),
                conversation_id=conversation_id,
                role=role,
                content=content,
                context_json=json.dumps(context_sources or []),
            )
            db.add(message)
            conversation.updated_at = datetime.utcnow()
            db.flush()
            return self._message_payload(message)

    def update_message(self, message_id: str, content: str, user_id: str = "anonymous") -> dict | None:
        with self.session() as db:
            message = (
                db.query(MessageRecord)
                .join(Conversation, Conversation.id == MessageRecord.conversation_id)
                .filter(MessageRecord.id == message_id, Conversation.user_id == user_id)
                .one_or_none()
            )
            if not message:
                return None
            message.content = content
            message.conversation.updated_at = datetime.utcnow()
            db.flush()
            return self._message_payload(message)

    def delete_message(self, message_id: str, user_id: str = "anonymous") -> bool:
        with self.session() as db:
            message = (
                db.query(MessageRecord)
                .join(Conversation, Conversation.id == MessageRecord.conversation_id)
                .filter(MessageRecord.id == message_id, Conversation.user_id == user_id)
                .one_or_none()
            )
            if not message:
                return False
            db.delete(message)
            return True

    def add_feedback(self, message_id: str, rating: int, comment: str | None = None, user_id: str = "anonymous") -> dict:
        with self.session() as db:
            message = (
                db.query(MessageRecord)
                .join(Conversation, Conversation.id == MessageRecord.conversation_id)
                .filter(MessageRecord.id == message_id, Conversation.user_id == user_id)
                .one_or_none()
            )
            if not message:
                raise ValueError("Message not found")
            feedback = FeedbackRecord(id=str(uuid4()), message_id=message_id, rating=rating, comment=comment)
            db.add(feedback)
            db.flush()
            return {
                "id": feedback.id,
                "message_id": feedback.message_id,
                "rating": feedback.rating,
                "comment": feedback.comment,
                "created_at": feedback.created_at.isoformat() if feedback.created_at else None,
            }

    def get_feedback(self, message_id: str, user_id: str = "anonymous") -> list[dict]:
        with self.session() as db:
            feedback = (
                db.query(FeedbackRecord)
                .join(MessageRecord, MessageRecord.id == FeedbackRecord.message_id)
                .join(Conversation, Conversation.id == MessageRecord.conversation_id)
                .filter(FeedbackRecord.message_id == message_id, Conversation.user_id == user_id)
                .all()
            )
            return [
                {
                    "id": item.id,
                    "message_id": item.message_id,
                    "rating": item.rating,
                    "comment": item.comment,
                    "created_at": item.created_at.isoformat() if item.created_at else None,
                }
                for item in feedback
            ]

    def save_attachment(self, message_id: str, filename: str, mime_type: str | None, data: bytes, user_id: str = "anonymous") -> dict:
        timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        safe_name = filename.replace("/", "_")
        attachment_dir = Path(HISTORY_ATTACHMENTS_DIR) / message_id
        attachment_dir.mkdir(parents=True, exist_ok=True)
        file_path = attachment_dir / f"{timestamp}_{safe_name}"
        file_path.write_bytes(data)

        with self.session() as db:
            message = (
                db.query(MessageRecord)
                .join(Conversation, Conversation.id == MessageRecord.conversation_id)
                .filter(MessageRecord.id == message_id, Conversation.user_id == user_id)
                .one_or_none()
            )
            if not message:
                raise ValueError("Message not found")
            attachment = AttachmentRecord(
                id=str(uuid4()),
                message_id=message_id,
                filename=filename,
                mime_type=mime_type,
                file_path=str(file_path),
            )
            db.add(attachment)
            db.flush()
            return {
                "id": attachment.id,
                "message_id": attachment.message_id,
                "filename": attachment.filename,
                "mime_type": attachment.mime_type,
                "file_path": attachment.file_path,
                "created_at": attachment.created_at.isoformat() if attachment.created_at else None,
            }

    def list_attachments(self, message_id: str, user_id: str = "anonymous") -> list[dict]:
        with self.session() as db:
            attachments = (
                db.query(AttachmentRecord)
                .join(MessageRecord, MessageRecord.id == AttachmentRecord.message_id)
                .join(Conversation, Conversation.id == MessageRecord.conversation_id)
                .filter(AttachmentRecord.message_id == message_id, Conversation.user_id == user_id)
                .all()
            )
            return [
                {
                    "id": attachment.id,
                    "message_id": attachment.message_id,
                    "filename": attachment.filename,
                    "mime_type": attachment.mime_type,
                    "file_path": attachment.file_path,
                    "created_at": attachment.created_at.isoformat() if attachment.created_at else None,
                }
                for attachment in attachments
            ]

    def clear_user(self, user_id: str = "anonymous") -> dict:
        with self.session() as db:
            conversations = db.query(Conversation).filter(Conversation.user_id == user_id).all()
            conversation_ids = [conversation.id for conversation in conversations]
            messages = []
            attachments = []
            feedback = []
            if conversation_ids:
                messages = db.query(MessageRecord).filter(MessageRecord.conversation_id.in_(conversation_ids)).all()
                message_ids = [message.id for message in messages]
                if message_ids:
                    attachments = db.query(AttachmentRecord).filter(AttachmentRecord.message_id.in_(message_ids)).all()
                    feedback = db.query(FeedbackRecord).filter(FeedbackRecord.message_id.in_(message_ids)).all()

            for attachment in attachments:
                try:
                    Path(attachment.file_path).unlink(missing_ok=True)
                except Exception:
                    pass

            deleted_counts = {
                "conversations_deleted": len(conversations),
                "messages_deleted": len(messages),
                "feedback_deleted": len(feedback),
                "attachments_deleted": len(attachments),
            }

            if attachments:
                db.query(AttachmentRecord).filter(AttachmentRecord.id.in_([item.id for item in attachments])).delete(synchronize_session=False)
            if feedback:
                db.query(FeedbackRecord).filter(FeedbackRecord.id.in_([item.id for item in feedback])).delete(synchronize_session=False)
            if messages:
                db.query(MessageRecord).filter(MessageRecord.id.in_([item.id for item in messages])).delete(synchronize_session=False)
            if conversations:
                db.query(Conversation).filter(Conversation.id.in_([item.id for item in conversations])).delete(synchronize_session=False)

            return deleted_counts

    def prune_conversations(self, user_id: str = "anonymous", max_keep: int = 50) -> dict:
        max_keep = max(1, max_keep)
        with self.session() as db:
            conversations = (
                db.query(Conversation)
                .filter(Conversation.user_id == user_id)
                .order_by(Conversation.updated_at.desc())
                .all()
            )

            to_delete = conversations[max_keep:]
            removed_counts = {
                "conversations_deleted": 0,
                "messages_deleted": 0,
                "feedback_deleted": 0,
                "attachments_deleted": 0,
            }

            for conversation in to_delete:
                for message in conversation.messages:
                    removed_counts["messages_deleted"] += 1
                    removed_counts["feedback_deleted"] += len(message.feedback)
                    removed_counts["attachments_deleted"] += len(message.attachments)
                    for attachment in message.attachments:
                        try:
                            Path(attachment.file_path).unlink(missing_ok=True)
                        except Exception:
                            pass
                removed_counts["conversations_deleted"] += 1
                db.delete(conversation)

            return removed_counts

    def clear_all(self) -> dict:
        with self.session() as db:
            attachments = db.query(AttachmentRecord).all()
            for attachment in attachments:
                try:
                    Path(attachment.file_path).unlink(missing_ok=True)
                except Exception:
                    pass

            attachments_deleted = db.query(AttachmentRecord).delete(synchronize_session=False)
            feedback_deleted = db.query(FeedbackRecord).delete(synchronize_session=False)
            messages_deleted = db.query(MessageRecord).delete(synchronize_session=False)
            conversations_deleted = db.query(Conversation).delete(synchronize_session=False)

        attachments_dir = Path(HISTORY_ATTACHMENTS_DIR)
        if attachments_dir.exists():
            shutil.rmtree(attachments_dir, ignore_errors=True)
        attachments_dir.mkdir(parents=True, exist_ok=True)

        return {
            "conversations_deleted": int(conversations_deleted or 0),
            "messages_deleted": int(messages_deleted or 0),
            "feedback_deleted": int(feedback_deleted or 0),
            "attachments_deleted": int(attachments_deleted or 0),
        }


history_service = HistoryService()
