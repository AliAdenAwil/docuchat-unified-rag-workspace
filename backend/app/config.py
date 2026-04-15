import os
from dotenv import load_dotenv

load_dotenv()

# LLM
LLM_PROVIDER    = os.getenv("LLM_PROVIDER", "ollama").lower()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
OLLAMA_MODEL    = os.getenv("OLLAMA_MODEL", "llama3.2")
GROQ_BASE_URL   = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
GROQ_MODEL      = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_API_KEY    = os.getenv("GROQ_API_KEY", "")

# SQL service
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/docuchat.db")
SQL_SERVICE_ENABLED = os.getenv("SQL_SERVICE_ENABLED", "true").lower() == "true"
SQL_SERVICE_MAX_ROWS = int(os.getenv("SQL_SERVICE_MAX_ROWS", "50"))

# History service
HISTORY_DB_URL = os.getenv("HISTORY_DB_URL", "sqlite:///./data/history.db")
HISTORY_ATTACHMENTS_DIR = os.getenv("HISTORY_ATTACHMENTS_DIR", "./data/attachments")

# REST service
REST_SERVICE_TIMEOUT = int(os.getenv("REST_SERVICE_TIMEOUT", "20"))
REST_ENDPOINTS_FILE = os.getenv("REST_ENDPOINTS_FILE", "")
OMDB_API_KEY = os.getenv("OMDB_API_KEY", "")
# Auto-discovery: list API root URLs → auto-generate endpoint registry
API_ROOTS_FILE = os.getenv("API_ROOTS_FILE", "")
REST_ENDPOINTS_CACHE = os.getenv("REST_ENDPOINTS_CACHE", "./data/rest_endpoints_cache.json")

# Web scraper
WIKIPEDIA_USER_AGENT = os.getenv("WIKIPEDIA_USER_AGENT", "DocuChat/1.0 (public Wikipedia scraper)")
WEB_SCRAPER_TIMEOUT = int(os.getenv("WEB_SCRAPER_TIMEOUT", "20"))
MAX_WEB_TEXT_CHARS = int(os.getenv("MAX_WEB_TEXT_CHARS", "4000"))

# Embeddings
EMBED_MODEL = os.getenv("EMBED_MODEL", "all-MiniLM-L6-v2")

# Vector store
VECTOR_DB_URL = os.getenv("VECTOR_DB_URL", "sqlite:///./data/vector_store.db")
VECTOR_COLLECTION_NAME = os.getenv("VECTOR_COLLECTION_NAME", "documents")

# Server
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT = int(os.getenv("APP_PORT", "8000"))

# CORS
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

# RAG
TOP_K_RESULTS    = int(os.getenv("TOP_K_RESULTS", "5"))
MAX_SCRAPE_PAGES = int(os.getenv("MAX_SCRAPE_PAGES", "50"))

# Retention
MAX_CONVERSATIONS_PER_USER = int(os.getenv("MAX_CONVERSATIONS_PER_USER", "50"))
MAX_DOCUMENTS_PER_USER = int(os.getenv("MAX_DOCUMENTS_PER_USER", "500"))
USER_INACTIVITY_DAYS = int(os.getenv("USER_INACTIVITY_DAYS", "2"))

# Starter seed data
STARTER_SQL_SEED_ENABLED = os.getenv("STARTER_SQL_SEED_ENABLED", "true").lower() == "true"
STARTER_DOCS_SEED_ENABLED = os.getenv("STARTER_DOCS_SEED_ENABLED", "true").lower() == "true"
