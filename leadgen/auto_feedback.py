"""Automatic feedback writer for latest scored leads.

Rules:
  - If latest run has llm_error=1, write thumbs_down.
  - Optionally, if score is in a configurable low-confidence band, write thumbs_down.

By default, existing feedback is preserved unless --overwrite is passed.

Usage:
    python -m leadgen.auto_feedback
    python -m leadgen.auto_feedback --apply-low-confidence --low 4 --high 6
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


DB_PATH = Path(__file__).parent / "eval_log.db"


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def apply_auto_feedback(
    db_path: Path,
    apply_low_confidence: bool = False,
    low_score: int = 4,
    high_score: int = 6,
    overwrite: bool = False,
) -> tuple[int, int]:
    """Apply automatic feedback to the latest run for each contact.

    Returns:
        (updated_count, scanned_count)
    """
    conn = sqlite3.connect(db_path)

    has_llm_error = _has_column(conn, "scoring_runs", "llm_error")
    llm_error_expr = "COALESCE(sr.llm_error, 0)" if has_llm_error else "0"

    rows = conn.execute(
        f"""
        SELECT
            sr.id,
            sr.contact_id,
            COALESCE(sr.score, 0) AS score,
            COALESCE(sr.human_feedback, '') AS human_feedback,
            {llm_error_expr} AS llm_error,
            COALESCE(sr.justification, '') AS justification
        FROM scoring_runs sr
        WHERE sr.id IN (
            SELECT MAX(id) FROM scoring_runs GROUP BY contact_id
        )
        """
    ).fetchall()

    updates: list[tuple[str, int]] = []
    for run_id, _contact_id, score, feedback, llm_error, justification in rows:
        if feedback and not overwrite:
            continue

        inferred_llm_error = bool(llm_error) or (
            "LLM fallback used because" in justification
        )

        auto_feedback = ""
        if inferred_llm_error:
            auto_feedback = "thumbs_down"
        elif apply_low_confidence and low_score <= int(score) <= high_score:
            auto_feedback = "thumbs_down"

        if auto_feedback:
            updates.append((auto_feedback, int(run_id)))

    conn.executemany(
        "UPDATE scoring_runs SET human_feedback = ? WHERE id = ?",
        updates,
    )
    conn.commit()
    conn.close()
    return len(updates), len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply automatic feedback to scored leads.")
    parser.add_argument(
        "--apply-low-confidence",
        action="store_true",
        help="Also mark low-confidence score band as thumbs_down.",
    )
    parser.add_argument(
        "--low",
        type=int,
        default=4,
        help="Low-confidence lower score bound (inclusive).",
    )
    parser.add_argument(
        "--high",
        type=int,
        default=6,
        help="Low-confidence upper score bound (inclusive).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing human_feedback values on latest rows.",
    )
    args = parser.parse_args()

    if args.low > args.high:
        raise SystemExit("--low cannot be greater than --high")

    updated, scanned = apply_auto_feedback(
        DB_PATH,
        apply_low_confidence=args.apply_low_confidence,
        low_score=max(1, min(10, args.low)),
        high_score=max(1, min(10, args.high)),
        overwrite=args.overwrite,
    )

    print(f"Auto feedback scanned: {scanned} latest leads")
    print(f"Auto feedback updated: {updated} leads")


if __name__ == "__main__":
    main()
