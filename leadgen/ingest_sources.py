"""
Ingest phase — run this once before score_leads.py.

What it does:
    1. Scrapes a few real wealth management / fintech pages using DocuChat's WebScraperService
    2. Ingests local demo assets from leadgen/assets/ (campaign metrics, ICP notes,
         messaging notes, etc.)
    3. Optionally ingests a local PDF via PyMuPDF (fitz)
    4. Stores everything in the shared SQLite vector store under user_id='leadgen'

Usage:
    python -m leadgen.ingest_sources
    python -m leadgen.ingest_sources --pdf path/to/whitepaper.pdf
        python -m leadgen.ingest_sources --skip-web
"""

from __future__ import annotations

import argparse
import csv
from io import BytesIO
import sys
from pathlib import Path
from typing import Any

# Ensure project root is on the path when run directly
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.app.services.ingestion import IngestionService
from leadgen import DEMO_USER_ID

# ── Configuration ─────────────────────────────────────────────────────────────

ASSETS_DIR = Path(__file__).parent / "assets"
HUBSPOT_SAMPLE_PATH = ASSETS_DIR / "hubspot_contacts_sample.csv"
OCR_ENGINE: Any = None

# Real, publicly accessible wealth-management / fintech pages
COMPETITOR_URLS: list[str] = [
    "https://www.investopedia.com/terms/w/wealthmanagement.asp",
    "https://www.investopedia.com/terms/f/fintech.asp",
    "https://en.wikipedia.org/wiki/Wealth_management",
    "https://en.wikipedia.org/wiki/Financial_technology",
]

# ── Main ──────────────────────────────────────────────────────────────────────

def ingest_urls(svc: IngestionService) -> None:
    print("Scraping competitor / reference pages...")
    for url in COMPETITOR_URLS:
        try:
            result = svc.ingest_source(url, user_id=DEMO_USER_ID)
            chunks = result.get("chunks_created", 0)
            print(f"  [OK]  {url}  →  {chunks} chunks")
        except Exception as exc:
            print(f"  [ERR] {url}  →  {exc}")


def ingest_local_assets(svc: IngestionService, assets_dir: Path) -> None:
    if not assets_dir.exists():
        print(f"[WARN] Local asset directory not found: {assets_dir}")
        return

    print(f"Ingesting local assets from {assets_dir.name}...")
    result = svc.ingest_directory(str(assets_dir), user_id=DEMO_USER_ID)
    if result.get("status") != "success":
        print(f"  [ERR] {result.get('message', 'Unknown error')}")
        return

    print(
        f"  [OK]  {result['successful']}/{result['total_files']} files "
        f"→  {result['total_chunks']} chunks"
    )
    for file_info in result.get("files", []):
        if "error" in file_info:
            print(f"    [ERR] {file_info['file']}: {file_info['error']}")

    pdf_paths = sorted(path for path in assets_dir.rglob("*.pdf") if path.is_file())
    if pdf_paths:
        print(f"Ingesting PDF assets from {assets_dir.name}...")
        for pdf_path in pdf_paths:
            ingest_pdf(svc, str(pdf_path))


def ingest_hubspot_csv(svc: IngestionService, csv_path: Path) -> None:
    if not csv_path.exists():
        print(f"[WARN] HubSpot CSV not found: {csv_path}")
        return

    print(f"Ingesting HubSpot export: {csv_path.name}...")
    try:
        with csv_path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except Exception as exc:
        print(f"  [ERR] Failed to read HubSpot CSV: {exc}")
        return

    if not rows:
        print("  [WARN] HubSpot CSV is empty.")
        return

    chunk_count = 0
    for row in rows:
        contact_id = row.get("id") or row.get("contact_id") or row.get("hs_object_id") or "unknown"
        first_name = row.get("first_name") or row.get("firstname") or row.get("First Name") or ""
        last_name = row.get("last_name") or row.get("lastname") or row.get("Last Name") or ""
        name = (f"{first_name} {last_name}").strip() or row.get("name") or contact_id
        company = row.get("company") or row.get("Company") or "Unknown company"
        title = row.get("title") or row.get("jobtitle") or row.get("Title") or "Unknown title"
        industry = row.get("industry") or row.get("Industry") or "Unknown industry"
        last_activity = row.get("last_activity_date") or row.get("last_contacted") or row.get("Last Activity Date") or "unknown"
        lifecycle = row.get("lifecyclestage") or row.get("lifecycle_stage") or row.get("Lifecycle Stage") or "unknown"

        profile_text = (
            f"HubSpot contact export\n"
            f"Contact ID: {contact_id}\n"
            f"Name: {name}\n"
            f"Title: {title}\n"
            f"Company: {company}\n"
            f"Industry: {industry}\n"
            f"Lifecycle stage: {lifecycle}\n"
            f"Last activity date: {last_activity}\n"
            f"Email: {row.get('email') or row.get('Email') or 'unknown'}\n"
        )
        result = svc.ingest_text(profile_text, source=f"hubspot:{csv_path.name}", user_id=DEMO_USER_ID)
        if result.get("status") == "success":
            chunk_count += result.get("chunks_created", 0)
        else:
            print(f"  [ERR] {name} → {result.get('message', 'ingestion failed')}")

    print(f"  [OK]  {len(rows)} contacts → {chunk_count} chunks")


def get_ocr_engine() -> Any:
    global OCR_ENGINE
    if OCR_ENGINE is not None:
        return OCR_ENGINE

    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        OCR_ENGINE = False
        return None

    try:
        OCR_ENGINE = RapidOCR()
    except Exception as exc:
        OCR_ENGINE = False
        print(f"  [WARN] OCR engine unavailable: {exc}")
        return None

    return OCR_ENGINE


def ocr_image_bytes(image_bytes: bytes) -> str:
    engine = get_ocr_engine()
    if engine is None:
        return ""

    try:
        from PIL import Image
        import numpy as np
    except ImportError:
        return ""

    try:
        image = Image.open(BytesIO(image_bytes)).convert("RGB")
        image_array = np.array(image)
        result = engine(image_array)
        if not result:
            return ""

        lines: list[str] = []
        for item in result[0] if isinstance(result, tuple) else result:
            try:
                text = item[1]
            except Exception:
                continue
            if text:
                lines.append(str(text).strip())
        return "\n".join(line for line in lines if line)
    except Exception as exc:
        print(f"  [WARN] OCR failed on embedded image: {exc}")
        return ""

def ocr_pdf_page(page: Any, document: Any) -> str:
    ocr_blocks: list[str] = []

    try:
        embedded_images = page.get_images(full=True)
    except Exception:
        embedded_images = []

    for image_index, image_info in enumerate(embedded_images, start=1):
        xref = image_info[0]
        try:
            extracted = document.extract_image(xref)
            image_bytes = extracted.get("image")
        except Exception:
            image_bytes = None

        if not image_bytes:
            continue

        ocr_text = ocr_image_bytes(image_bytes).strip()
        if ocr_text:
            ocr_blocks.append(f"[OCR image {image_index}]\n{ocr_text}")

    if ocr_blocks:
        return "\n\n".join(ocr_blocks)

    try:
        import fitz
    except ImportError:
        return ""

    try:
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
    except Exception as exc:
        print(f"  [WARN] Could not render page for OCR: {exc}")
        return ""

    try:
        from PIL import Image
        import numpy as np

        image = Image.frombytes("RGB", [pixmap.width, pixmap.height], pixmap.samples)
        image_array = np.array(image)
        result = engine(image_array)
        if not result:
            return ""

        lines: list[str] = []
        for item in result[0] if isinstance(result, tuple) else result:
            try:
                text = item[1]
            except Exception:
                continue
            if text:
                lines.append(str(text).strip())
        return "\n".join(line for line in lines if line)
    except Exception as exc:
        print(f"  [WARN] OCR failed on page {getattr(page, 'number', '?') + 1 if hasattr(page, 'number') else '?'}: {exc}")
        return ""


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
        pages_text: list[str] = []
        image_count = 0
        for page_number, page in enumerate(doc, start=1):
            page_text = page.get_text("text").strip()
            images = page.get_images(full=True)
            image_count += len(images)
            ocr_text = ""
            if images or len(page_text) < 40:
                ocr_text = ocr_pdf_page(page, doc).strip()

            page_block = [f"[Page {page_number}]"]
            if page_text:
                page_block.append(page_text)
            if ocr_text:
                page_block.append("[OCR text]")
                page_block.append(ocr_text)
            if images:
                page_block.append(f"[Embedded images on page {page_number}: {len(images)}]")
            elif not page_text:
                page_block.append("[No selectable text on this page]")

            pages_text.append("\n".join(page_block))

        full_text = "\n\n".join(pages_text).strip()
        if not full_text:
            print("  [WARN] PDF appears to have no extractable text (may be image-only).")
            return
        result = svc.ingest_text(full_text, source=path.name, user_id=DEMO_USER_ID)
        image_note = f", {image_count} images detected" if image_count else ""
        print(f"  [OK]  {path.name}  →  {result.get('chunks_created', 0)} chunks{image_note}")
    except Exception as exc:
        print(f"  [ERR] PDF ingestion failed: {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest sources for lead scoring context.")
    parser.add_argument("--pdf", metavar="PATH", help="Path to a local PDF to ingest (optional)")
    parser.add_argument("--hubspot-csv", metavar="PATH", help="Path to a HubSpot contacts CSV export")
    parser.add_argument("--assets-dir", default=str(ASSETS_DIR), help="Directory containing local demo assets")
    parser.add_argument("--skip-web", action="store_true", help="Skip scraping public web sources")
    parser.add_argument("--skip-local", action="store_true", help="Skip local demo assets")
    args = parser.parse_args()

    svc = IngestionService()

    if not args.skip_web:
        ingest_urls(svc)

    if not args.skip_local:
        ingest_local_assets(svc, Path(args.assets_dir))

    if args.hubspot_csv:
        ingest_hubspot_csv(svc, Path(args.hubspot_csv))
    elif HUBSPOT_SAMPLE_PATH.exists() and not args.skip_local:
        ingest_hubspot_csv(svc, HUBSPOT_SAMPLE_PATH)

    if args.pdf:
        ingest_pdf(svc, args.pdf)

    print("\nIngestion complete. Run score_leads.py next.")


if __name__ == "__main__":
    main()
