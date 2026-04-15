"""Lightweight SQLite-backed vector store for local document search."""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

from sqlalchemy import DateTime, String, Text, create_engine, select, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from backend.app.config import VECTOR_DB_URL, VECTOR_COLLECTION_NAME
from backend.app.services.embedder import embedder_service


class Base(DeclarativeBase):
    pass


class VectorDocument(Base):
    __tablename__ = "vector_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    collection: Mapped[str] = mapped_column(String(128), index=True)
    content: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[str] = mapped_column(Text)
    embedding_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class VectorStoreService:
    def __init__(self) -> None:
        db_url = VECTOR_DB_URL
        connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
        self.engine = create_engine(db_url, future=True, connect_args=connect_args)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False)
        if db_url.startswith("sqlite"):
            db_path = db_url.replace("sqlite:///", "")
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        Base.metadata.create_all(self.engine)

    def _cosine_distance(self, left: list[float], right: list[float]) -> float:
        dot_product = sum(a * b for a, b in zip(left, right))
        left_norm = math.sqrt(sum(value * value for value in left))
        right_norm = math.sqrt(sum(value * value for value in right))
        if left_norm == 0 or right_norm == 0:
            return 1.0
        similarity = dot_product / (left_norm * right_norm)
        return 1.0 - similarity

    def add_documents(self, documents: list[str], metadatas: list[dict] | None = None, ids: list[str] | None = None) -> None:
        if not documents:
            return

        embeddings = embedder_service.embed_batch(documents)
        metadata_list = metadatas or [{} for _ in documents]
        id_list = ids or [f"doc_{index}" for index in range(len(documents))]

        with self.SessionLocal() as session:
            for document_id, content, metadata, embedding in zip(id_list, documents, metadata_list, embeddings):
                existing = session.get(VectorDocument, document_id)
                if existing:
                    existing.content = content
                    existing.metadata_json = json.dumps(metadata)
                    existing.embedding_json = json.dumps(embedding)
                    existing.collection = VECTOR_COLLECTION_NAME
                    existing.created_at = datetime.utcnow()
                else:
                    session.add(
                        VectorDocument(
                            id=document_id,
                            collection=VECTOR_COLLECTION_NAME,
                            content=content,
                            metadata_json=json.dumps(metadata),
                            embedding_json=json.dumps(embedding),
                        )
                    )
            session.commit()

    def query(self, query_text: str, n_results: int = 5, user_id: str = "anonymous") -> dict:
        query_embedding = embedder_service.embed(query_text)
        with self.SessionLocal() as session:
            rows = session.execute(
                select(VectorDocument).where(VectorDocument.collection == VECTOR_COLLECTION_NAME)
            ).scalars().all()

        scored_rows = []
        for row in rows:
            metadata = json.loads(row.metadata_json)
            if metadata.get("user_id") != user_id:
                continue
            embedding = json.loads(row.embedding_json)
            scored_rows.append((self._cosine_distance(query_embedding, embedding), row))

        scored_rows.sort(key=lambda item: item[0])
        top_rows = scored_rows[:n_results]

        return {
            "documents": [[row.content for _, row in top_rows]],
            "metadatas": [[json.loads(row.metadata_json) for _, row in top_rows]],
            "distances": [[distance for distance, _ in top_rows]],
        }

    def delete_all(self, user_id: str | None = None) -> None:
        with self.SessionLocal() as session:
            query = session.query(VectorDocument)
            if user_id is not None:
                rows = query.all()
                for row in rows:
                    metadata = json.loads(row.metadata_json)
                    if metadata.get("user_id") == user_id:
                        session.delete(row)
            else:
                query.delete(synchronize_session=False)
            session.commit()

    def prune_documents(self, user_id: str = "anonymous", max_keep: int = 500) -> int:
        max_keep = max(1, max_keep)
        removed = 0
        with self.SessionLocal() as session:
            rows = session.execute(
                select(VectorDocument)
                .where(VectorDocument.collection == VECTOR_COLLECTION_NAME)
                .order_by(VectorDocument.created_at.desc())
            ).scalars().all()

            user_rows: list[VectorDocument] = []
            for row in rows:
                metadata = json.loads(row.metadata_json)
                if metadata.get("user_id") == user_id:
                    user_rows.append(row)

            for row in user_rows[max_keep:]:
                session.delete(row)
                removed += 1

            session.commit()
        return removed

    def get_stats(self, user_id: str | None = None) -> dict:
        with self.SessionLocal() as session:
            rows = session.execute(
                select(VectorDocument).where(VectorDocument.collection == VECTOR_COLLECTION_NAME)
            ).scalars().all()
            if user_id is not None:
                count = sum(1 for row in rows if json.loads(row.metadata_json).get("user_id") == user_id)
            else:
                count = len(rows)
        return {
            "collection_name": VECTOR_COLLECTION_NAME,
            "document_count": int(count or 0),
            "embedding_dimension": len(embedder_service.embed("test")),
        }

    def list_documents(self, limit: int = 20, source_contains: str | None = None, user_id: str | None = None) -> list[dict]:
        with self.SessionLocal() as session:
            stmt = (
                select(VectorDocument)
                .where(VectorDocument.collection == VECTOR_COLLECTION_NAME)
                .order_by(VectorDocument.created_at.desc())
                .limit(max(1, min(limit, 200)))
            )
            rows = session.execute(stmt).scalars().all()

        documents: list[dict] = []
        for row in rows:
            metadata = json.loads(row.metadata_json)
            if user_id is not None and metadata.get("user_id") != user_id:
                continue
            source = str(metadata.get("source", ""))
            if source_contains and source_contains.lower() not in source.lower():
                continue
            documents.append(
                {
                    "id": row.id,
                    "source": source,
                    "doc_id": metadata.get("doc_id"),
                    "chunk_index": metadata.get("chunk_index"),
                    "total_chunks": metadata.get("total_chunks"),
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                    "snippet": row.content[:400],
                }
            )
        return documents


vector_store = VectorStoreService()
