"""
Ingest phase — run this once before score_leads.py.

What it does:
  1. Scrapes 3 real wealth management / fintech pages using DocuChat's WebScraperService
  2. Optionally ingests a local PDF via PyMuPDF (fitz)
  3. Stores everything in the shared SQLite vector store under user_id='leadgen'

Usage:
    python -m leadgen.ingest_sources
    python -m leadgen.ingest_sources --pdf path/to/whitepaper.pdf
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure project root is on the path when run directly
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.app.services.ingestion import IngestionService

# ── Configuration ─────────────────────────────────────────────────────────────

LEADGEN_USER = "leadgen"

# Real, publicly accessible wealth-management / fintech pages
COMPETITOR_URLS: list[str] = [
    "https://www.investopedia.com/terms/w/wealthmanagement.asp",
    "https://www.investopedia.com/terms/f/fintech.asp",
    "https://en.wikipedia.org/wiki/Wealth_management",
]

# ── Main ──────────────────────────────────────────────────────────────────────

def ingest_urls(svc: IngestionService) -> None:
    print("Scraping competitor / reference pages...")
    for url in COMPETITOR_URLS:
        try:
            result = svc.ingest_source(url, user_id=LEADGEN_USER)
            status = result.get("status", "unknown")
            chunks = result.get("chunks_created", 0)
            print(f"  [OK]  {url}  →  {chunks} chunks")
        except Exception as exc:
            print(f"  [ERR] {url}  →  {exc}")


def ingest_pdf(svc: IngestionService, pdf_path: str) -> None:
    path = Path(pdf_path)
    if not path.exists():
        print(f"  [ERR] PDF not found: {pdf_path}")
        return

    try:
        import fitz  # PyMuPDF
    except ImportError:
        print("  [ERR] PyMuPDF not installed. Run: pip install pymupdf")
        return

    print(f"Extracting text from PDF: {path.name}")
    try:
        doc = fitz.open(str(path))
        pages_text = [page.get_text() for page in doc]
        full_text = "\n".join(pages_text).strip()
        if not full_text:
            print("  [WARN] PDF appears to have no extractable text (may be image-only).")
            return
        result = svc.ingest_text(full_text, source=path.name, user_id=LEADGEN_USER)
        print(f"  [OK]  {path.name}  →  {result.get('chunks_created', 0)} chunks")
    except Exception as exc:
        print(f"  [ERR] PDF ingestion failed: {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest sources for lead scoring context.")
    parser.add_argument("--pdf", metavar="PATH", help="Path to a local PDF to ingest (optional)")
    args = parser.parse_args()

    svc = IngestionService()

    ingest_urls(svc)

    if args.pdf:
        ingest_pdf(svc, args.pdf)

    print("\nIngestion complete. Run score_leads.py next.")


if __name__ == "__main__":
    main()
