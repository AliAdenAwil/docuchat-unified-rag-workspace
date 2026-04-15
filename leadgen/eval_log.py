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
            human_feedback   TEXT
        )
    """)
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
) -> None:
    """Append one scoring result to the log."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        INSERT INTO scoring_runs
            (run_at, contact_id, contact_name, company, industry,
             input_prompt, retrieved_chunks, score, justification)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
        ),
    )
    conn.commit()
    conn.close()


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
