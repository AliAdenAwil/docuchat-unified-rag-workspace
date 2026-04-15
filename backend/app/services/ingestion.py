"""Document ingestion pipeline — process and store documents."""

import uuid
from pathlib import Path

from backend.app.services.web_scraper import web_scraper_service
from backend.app.services.vector_store import vector_store


TEXT_FILE_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".json", ".jsonl", ".yaml", ".yml", ".rst"}


class IngestionService:
    def __init__(self, chunk_size: int = 1000, chunk_overlap: int = 100):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk_text(self, text: str) -> list[str]:
        """Split text into overlapping chunks."""
        if not text:
            return []
        chunks, start = [], 0
        text_len = len(text)
        while start < text_len:
            end = min(start + self.chunk_size, text_len)
            chunks.append(text[start:end])
            if end >= text_len:
                break
            start = max(end - self.chunk_overlap, start + 1)
        return chunks

    def ingest_text(self, text: str, source: str = "unknown", user_id: str = "anonymous") -> dict:
        """Ingest raw text and store in vector database."""
        if not text or not text.strip():
            return {"status": "error", "message": "Empty text provided"}
        chunks = self.chunk_text(text)
        doc_id = str(uuid.uuid4())
        chunk_ids = [f"{doc_id}_chunk_{i}" for i in range(len(chunks))]
        metadatas = [
            {
                "source": source,
                "user_id": user_id,
                "doc_id": doc_id,
                "chunk_index": i,
                "total_chunks": len(chunks),
            }
            for i in range(len(chunks))
        ]
        vector_store.add_documents(documents=chunks, metadatas=metadatas, ids=chunk_ids)
        return {
            "status": "success",
            "doc_id": doc_id,
            "chunks_created": len(chunks),
            "text_length": len(text),
        }

    def ingest_source(self, source_url: str, title: str | None = None, user_id: str = "anonymous") -> dict:
        """Scrape a public web page and ingest its text."""
        scraped = web_scraper_service.scrape_url(source_url)
        source_title = title or scraped.get("title") or source_url
        result = self.ingest_text(scraped["text"], source=source_url, user_id=user_id)
        result["source_type"] = scraped.get("source_type")
        result["source_title"] = source_title
        return result

    def ingest_file(self, file_path: str, source: str = None, user_id: str = "anonymous") -> dict:
        """Ingest a text file."""
        path = Path(file_path)
        if not path.exists():
            return {"status": "error", "message": f"File not found: {file_path}"}
        if not path.is_file():
            return {"status": "error", "message": f"Not a file: {file_path}"}
        try:
            text = path.read_text(encoding="utf-8")
        except Exception as e:
            return {"status": "error", "message": f"Error reading file: {e}"}
        if source is None:
            source = path.name
        return self.ingest_text(text, source=source, user_id=user_id)

    def ingest_content(self, content: str, title: str | None = None, user_id: str = "anonymous") -> dict:
        """Ingest raw content text and attach a title if provided."""
        return self.ingest_text(content, source=title or "user_content", user_id=user_id)

    def ingest_directory(self, dir_path: str, user_id: str = "anonymous") -> dict:
        """Ingest all text-like files from a directory."""
        path = Path(dir_path)
        if not path.exists():
            return {"status": "error", "message": f"Directory not found: {dir_path}"}
        if not path.is_dir():
            return {"status": "error", "message": f"Not a directory: {dir_path}"}
        results = {
            "status": "success",
            "total_files": 0,
            "successful": 0,
            "failed": 0,
            "total_chunks": 0,
            "files": []
        }
        for file_path in sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in TEXT_FILE_EXTENSIONS):
            results["total_files"] += 1
            result = self.ingest_file(str(file_path), source=file_path.relative_to(path).as_posix(), user_id=user_id)
            if result["status"] == "success":
                results["successful"] += 1
                results["total_chunks"] += result["chunks_created"]
                results["files"].append({"file": file_path.name, "chunks": result["chunks_created"]})
            else:
                results["failed"] += 1
                results["files"].append({"file": file_path.name, "error": result.get("message")})
        return results


ingestion_service = IngestionService()
