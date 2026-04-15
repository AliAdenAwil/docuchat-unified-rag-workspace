"""SQLite eval log — stores every scoring run and optional human feedback."""

import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "eval_log.db"


def init_db() -> None:
    """Create the scoring_runs table if it doesn't exist."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS scoring_runs (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at           TEXT    NOT NULL,
            contact_id       TEXT    NOT NULL,
            contact_name     TEXT    NOT NULL,
            company          TEXT    NOT NULL,
            industry         TEXT    NOT NULL,
            input_prompt     TEXT    NOT NULL,
            retrieved_chunks TEXT    NOT NULL,
            score            INTEGER,
            justification    TEXT,
            human_feedback   TEXT,
            llm_error        INTEGER NOT NULL DEFAULT 0
        )
    """)
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(scoring_runs)").fetchall()
    }
    if "llm_error" not in columns:
        conn.execute(
            "ALTER TABLE scoring_runs ADD COLUMN llm_error INTEGER NOT NULL DEFAULT 0"
        )
    conn.commit()
    conn.close()


def log_run(
    contact_id: str,
    contact_name: str,
    company: str,
    industry: str,
    input_prompt: str,
    retrieved_chunks: str,
    score: int,
    justification: str,
    llm_error: bool = False,
) -> None:
    """Append one scoring result to the log."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO scoring_runs
            (run_at, contact_id, contact_name, company, industry,
             input_prompt, retrieved_chunks, score, justification, llm_error)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            datetime.utcnow().isoformat(),
            contact_id,
            contact_name,
            company,
            industry,
            input_prompt,
            retrieved_chunks,
            score,
            justification,
            int(llm_error),
        ),
    )
    conn.commit()
    conn.close()


def fetch_latest_llm_error_contact_ids() -> set[str]:
    """Return contact IDs whose latest run used fallback due to an LLM error."""
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        """
        SELECT contact_id
        FROM scoring_runs sr
        WHERE sr.id IN (
            SELECT MAX(id) FROM scoring_runs GROUP BY contact_id
        )
        AND (
            COALESCE(sr.llm_error, 0) = 1
            OR sr.justification LIKE '%LLM fallback used because%'
        )
        """
    ).fetchall()
    conn.close()
    return {row[0] for row in rows}


def set_feedback(contact_name: str, feedback: str) -> None:
    """Write human feedback (thumbs_up / thumbs_down) for the latest run of a contact."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        UPDATE scoring_runs
        SET human_feedback = ?
        WHERE contact_name = ?
          AND id = (
              SELECT id FROM scoring_runs
              WHERE contact_name = ?
              ORDER BY run_at DESC
              LIMIT 1
          )
        """,
        (feedback, contact_name, contact_name),
    )
    conn.commit()
    conn.close()


def fetch_latest_runs() -> list[tuple]:
    """Return the latest scoring run per contact, sorted by score descending."""
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        """
        SELECT contact_id, contact_name, company, industry,
               score, justification, run_at, human_feedback
        FROM scoring_runs
        WHERE id IN (
            SELECT MAX(id) FROM scoring_runs GROUP BY contact_id
        )
        ORDER BY score DESC
        """
    ).fetchall()
    conn.close()
    return rows
