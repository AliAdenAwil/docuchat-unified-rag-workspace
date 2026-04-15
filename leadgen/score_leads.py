"""
Lead scoring loop — run after ingest_sources.py.

What it does:
  1. Reads contacts from contacts.csv
  2. For each contact, builds a retrieval query and fetches the top-3 chunks
     from the vector store (user_id='leadgen')
  3. Sends contact details + retrieved context to the LLM and asks for a
     1-10 fit score with a one-sentence justification
  4. Logs every input/output to eval_log.db for later review / human feedback

Usage:
    python -m leadgen.score_leads
    python -m leadgen.score_leads --only-llm-errors
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from datetime import date, datetime

# Ensure project root is on the path when run directly
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.app.services.vector_store import VectorStoreService
from backend.app.services.llm import LLMService
from leadgen import DEMO_USER_ID
from leadgen.eval_log import fetch_latest_llm_error_contact_ids, init_db, log_run

# ── Configuration ─────────────────────────────────────────────────────────────

CONTACTS_PATH = Path(__file__).parent / "contacts.csv"
TOP_K = 3  # number of retrieved chunks per contact

RELEVANT_INDUSTRY_HINTS = (
    "wealth management",
    "financial services",
    "fintech",
    "investment management",
    "asset management",
    "private wealth",
    "family office",
    "financial advisory",
    "trust services",
)

SENIOR_TITLE_HINTS = (
    "ceo",
    "coo",
    "cro",
    "cmo",
    "vp",
    "vice president",
    "head of",
    "director",
    "founding partner",
    "managing partner",
    "president",
    "chief",
)

SCORE_PROMPT_TEMPLATE = """\
You are a demand generation analyst evaluating a B2B sales lead for a wealth \
management fintech company.

## Contact
- Name: {name}
- Title: {title}
- Company: {company}
- Company Size: {company_size}
- Industry: {industry}
- Last Activity: {last_activity}

## Relevant Market Context (retrieved)
{context}

## Task
Score this lead's fit on a scale of 1–10, where:
- 10 = ideal fit (decision-maker at a mid-to-large wealth management / fintech
       firm, recently active)
-  1 = poor fit (irrelevant industry, junior title, or no recent engagement)

Consider the contact's seniority, their company's domain relevance, company size,
and recency of activity when scoring.

Respond ONLY with valid JSON in this exact format (no extra text):
{{"score": <integer 1-10>, "justification": "<one concise sentence>"}}
"""

# ── Helpers ───────────────────────────────────────────────────────────────────

def build_query(row: dict) -> str:
    """Construct a retrieval query from the contact's profile."""
    return (
        f"{row['industry']} wealth management fintech "
        f"{row['company']} {row['title']}"
    )


def parse_llm_response(response: str) -> tuple[int, str]:
    """Parse the LLM's JSON reply; fall back gracefully on malformed output."""
    try:
        data = json.loads(response.strip())
        return int(data["score"]), str(data["justification"])
    except Exception:
        score_match = re.search(r'"score"\s*:\s*(\d+)', response)
        just_match = re.search(r'"justification"\s*:\s*"([^"]+)"', response)
        score = int(score_match.group(1)) if score_match else 5
        justification = just_match.group(1) if just_match else response[:200].strip()
        return score, justification


def fallback_score_contact(row: dict) -> tuple[int, str]:
    """Produce a deterministic heuristic score when the LLM is unavailable."""
    title = str(row.get("title", "")).lower()
    industry = str(row.get("industry", "")).lower()
    company_size = str(row.get("company_size", "")).lower()
    last_activity = str(row.get("last_activity_date", "")).strip()

    score = 3
    reasons: list[str] = []

    if any(hint in title for hint in SENIOR_TITLE_HINTS):
        score += 2
        reasons.append("senior title")
    else:
        reasons.append("less senior title")

    if any(hint in industry for hint in RELEVANT_INDUSTRY_HINTS):
        score += 2
        reasons.append("relevant industry")
    else:
        reasons.append("weaker industry fit")

    if company_size in {"51-200", "201-500", "501-1000", "1001-5000"}:
        score += 1
        reasons.append("mid-market company size")

    try:
        activity_date = datetime.strptime(last_activity, "%Y-%m-%d").date()
        if (date.today() - activity_date).days <= 30:
            score += 1
            reasons.append("recent activity")
    except Exception:
        pass

    if any(term in title for term in ("analyst", "representative")):
        score -= 1
        reasons.append("junior title")

    score = max(1, min(10, score))
    return score, f"Fit assessment based on profile signals: {', '.join(reasons)}."


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Score leads with RAG context.")
    parser.add_argument(
        "--only-llm-errors",
        action="store_true",
        help=(
            "Only re-score leads whose latest previous run used LLM fallback due to an error."
        ),
    )
    args = parser.parse_args()

    init_db()

    vs = VectorStoreService()
    llm = LLMService()

    contacts: list[dict] = []
    with open(CONTACTS_PATH, newline="") as f:
        contacts = list(csv.DictReader(f))

    if args.only_llm_errors:
        failed_contact_ids = fetch_latest_llm_error_contact_ids()
        contacts = [row for row in contacts if row["id"] in failed_contact_ids]
        print(
            "Re-scoring only leads with latest LLM errors: "
            f"{len(contacts)} selected."
        )
    else:
        failed_contact_ids = set()

    print(f"Scoring {len(contacts)} leads...\n")

    results: list[tuple[int, str, str, str]] = []

    for row in contacts:
        name = f"{row['first_name']} {row['last_name']}"
        query = build_query(row)

        # ── Retrieval ───────────────────────────────────────────────────────
        retrieval = vs.query(query, n_results=TOP_K, user_id=DEMO_USER_ID)
        chunks: list[str] = (
            retrieval["documents"][0] if retrieval.get("documents") else []
        )
        context = "\n\n---\n\n".join(chunks) if chunks else (
            "No relevant context retrieved — score based on contact profile alone."
        )

        # ── Prompt + LLM call ───────────────────────────────────────────────
        prompt = SCORE_PROMPT_TEMPLATE.format(
            name=name,
            title=row["title"],
            company=row["company"],
            company_size=row["company_size"],
            industry=row["industry"],
            last_activity=row["last_activity_date"],
            context=context[:2000],  # cap to stay within typical context limits
        )

        try:
            response = llm.chat([{"role": "user", "content": prompt}])
            score, justification = parse_llm_response(response)
            llm_error = False
        except Exception as exc:
            score, justification = fallback_score_contact(row)
            llm_error = True

        # ── Log ─────────────────────────────────────────────────────────────
        log_run(
            contact_id=row["id"],
            contact_name=name,
            company=row["company"],
            industry=row["industry"],
            input_prompt=prompt,
            retrieved_chunks=context[:500],
            score=score,
            justification=justification,
            llm_error=llm_error,
        )

        results.append((score, name, row["company"], justification))
        score_bar = "#" * score + "." * (10 - score)
        print(f"  [{score:>2}/10] |{score_bar}| {name} @ {row['company']}")
        print(f"         {justification}\n")

    # ── Summary ─────────────────────────────────────────────────────────────
    results.sort(reverse=True)
    scored = [r for r in results if r[0] > 0]
    avg = sum(r[0] for r in scored) / len(scored) if scored else 0
    high_fit = sum(1 for r in scored if r[0] >= 7)

    print("─" * 60)
    print(f"  Leads scored : {len(results)}")
    print(f"  Average score: {avg:.1f} / 10")
    print(f"  High-fit (≥7): {high_fit}")
    print(f"  Logged to    : {(Path(__file__).parent / 'eval_log.db').resolve()}")
    print("─" * 60)


if __name__ == "__main__":
    main()
