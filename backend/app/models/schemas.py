from pydantic import BaseModel
from pydantic import Field
from typing import List, Optional, Any


class Message(BaseModel):
    role: str       # "user" | "assistant" | "system"
    content: str


class ChatRequest(BaseModel):
    messages: List[Message]
    stream: bool = True
    conversation_id: Optional[str] = None
    title: Optional[str] = None
    save_history: bool = True
    augment_rest: bool = False   # when True, REST data is fetched and included as extra context


class ContextSourceResponse(BaseModel):
    source: Optional[str] = None
    doc_id: Optional[str] = None
    chunk_index: Optional[int] = None
    total_chunks: Optional[int] = None
    created_at: Optional[str] = None
    similarity_score: Optional[float] = None
    content: Optional[str] = None


class ChatResponse(BaseModel):
    role: str = "assistant"
    content: str
    conversation_id: Optional[str] = None
    user_message_id: Optional[str] = None
    assistant_message_id: Optional[str] = None
    sources: List[ContextSourceResponse] = Field(default_factory=list)


class IngestRequest(BaseModel):
    url: Optional[str] = None
    content: Optional[str] = None
    title: Optional[str] = None
    max_pages: int = 20


class IngestResponse(BaseModel):
    message: str
    pages_scraped: int
    chunks_stored: int
    source_type: Optional[str] = None
    source_title: Optional[str] = None


class StatsResponse(BaseModel):
    documents_in_store: int
    collection: str


class IndexedDocumentPreview(BaseModel):
    id: str
    source: Optional[str] = None
    doc_id: Optional[str] = None
    chunk_index: Optional[int] = None
    total_chunks: Optional[int] = None
    created_at: Optional[str] = None
    snippet: str


class IndexedDocumentsResponse(BaseModel):
    total: int
    documents: List[IndexedDocumentPreview]


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None


class SQLChatRequest(BaseModel):
    messages: List[Message]


class SQLChatResponse(BaseModel):
    response: str
    sql: Optional[str] = None
    rows: Optional[List[dict[str, Any]]] = None
    error: Optional[str] = None


class RESTChatRequest(BaseModel):
    messages: List[Message]


class RESTChatResponse(BaseModel):
    response: str
    endpoint: Optional[str] = None
    data: Optional[Any] = None
    error: Optional[str] = None


class ConversationCreateRequest(BaseModel):
    title: Optional[str] = None


class ConversationUpdateRequest(BaseModel):
    title: Optional[str] = None


class ConversationResponse(BaseModel):
    id: str
    title: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class ConversationListResponse(BaseModel):
    conversations: List[ConversationResponse]


class HistoryMessageCreateRequest(BaseModel):
    conversation_id: Optional[str] = None
    role: str
    content: str
    context_sources: Optional[List[ContextSourceResponse]] = None


class HistoryMessageUpdateRequest(BaseModel):
    content: str


class HistoryMessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    created_at: Optional[str] = None
    context_sources: Optional[List[ContextSourceResponse]] = None


class FeedbackCreateRequest(BaseModel):
    message_id: str
    rating: int
    comment: Optional[str] = None


class FeedbackResponse(BaseModel):
    id: str
    message_id: str
    rating: int
    comment: Optional[str] = None
    created_at: Optional[str] = None


class AttachmentResponse(BaseModel):
    id: str
    message_id: str
    filename: str
    mime_type: Optional[str] = None
    file_path: str
    created_at: Optional[str] = None
