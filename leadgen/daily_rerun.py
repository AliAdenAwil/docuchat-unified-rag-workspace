"""Daily leadgen refresh runner.

Runs lead scoring plus optional auto-feedback and clustering when the latest
scoring run is older than the configured interval, or at a specific local
time in a configured timezone.

Usage:
    python -m leadgen.daily_rerun --once
    python -m leadgen.daily_rerun --loop
    python -m leadgen.daily_rerun --loop --run-at 09:00 --timezone America/Toronto
"""

from __future__ import annotations

import argparse
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


DB_PATH = Path(__file__).parent / "eval_log.db"


def _latest_run_at(db_path: Path) -> datetime | None:
    if not db_path.exists():
        return None

    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT MAX(run_at) FROM scoring_runs").fetchone()
    conn.close()

    if not row or not row[0]:
        return None

    try:
        return datetime.fromisoformat(str(row[0]))
    except ValueError:
        return None


def _run_module(module_name: str, module_args: list[str]) -> None:
    command = [sys.executable, "-m", module_name, *module_args]
    subprocess.run(command, check=True)


def _run_refresh(
    only_llm_errors: bool,
    skip_auto_feedback: bool,
    auto_feedback_low_confidence: bool,
    skip_cluster: bool,
) -> None:
    score_args: list[str] = []
    if only_llm_errors:
        score_args.append("--only-llm-errors")
    _run_module("leadgen.score_leads", score_args)

    if not skip_auto_feedback:
        auto_args: list[str] = []
        if auto_feedback_low_confidence:
            auto_args.append("--apply-low-confidence")
        _run_module("leadgen.auto_feedback", auto_args)

    if not skip_cluster:
        _run_module("leadgen.cluster_leads", [])


def _due_for_refresh(interval_hours: int) -> tuple[bool, datetime | None]:
    latest = _latest_run_at(DB_PATH)
    if latest is None:
        return True, None
    if latest.tzinfo is None:
        latest = latest.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - latest >= timedelta(hours=interval_hours), latest


def _parse_run_at(value: str) -> tuple[int, int]:
    try:
        hour_text, minute_text = value.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    except ValueError as exc:
        raise SystemExit("--run-at must be in HH:MM 24-hour format") from exc

    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        raise SystemExit("--run-at must be in HH:MM 24-hour format")
    return hour, minute


def _due_for_local_schedule(run_at: str, tz_name: str) -> tuple[bool, datetime | None, datetime]:
    latest = _latest_run_at(DB_PATH)
    if latest is not None and latest.tzinfo is None:
        latest = latest.replace(tzinfo=timezone.utc)

    try:
        tz = ZoneInfo(tz_name)
    except Exception as exc:
        raise SystemExit(f"Invalid timezone: {tz_name}") from exc

    hour, minute = _parse_run_at(run_at)
    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(tz)
    scheduled_local = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now_local < scheduled_local:
        scheduled_local = scheduled_local - timedelta(days=1)
    due_cutoff_utc = scheduled_local.astimezone(timezone.utc)

    if latest is None:
        return True, None, due_cutoff_utc
    return latest < due_cutoff_utc, latest, due_cutoff_utc


def main() -> None:
    parser = argparse.ArgumentParser(description="Run daily lead scoring refreshes.")
    parser.add_argument("--interval-hours", type=int, default=24, help="Refresh interval in hours")
    parser.add_argument(
        "--run-at",
        type=str,
        help="Run once per day at this local time (HH:MM, 24-hour).",
    )
    parser.add_argument(
        "--timezone",
        type=str,
        default="America/Toronto",
        help="IANA timezone for --run-at scheduling (default: America/Toronto).",
    )
    parser.add_argument("--loop", action="store_true", help="Keep running and execute refreshes on schedule")
    parser.add_argument("--once", action="store_true", help="Check once and run if due (default behavior)")
    parser.add_argument("--force", action="store_true", help="Run immediately even if not due")
    parser.add_argument("--only-llm-errors", action="store_true", help="Re-score only leads with latest LLM errors")
    parser.add_argument("--skip-auto-feedback", action="store_true", help="Skip automatic feedback stage")
    parser.add_argument(
        "--auto-feedback-low-confidence",
        action="store_true",
        help="Also auto-tag low-confidence scores as thumbs_down",
    )
    parser.add_argument("--skip-cluster", action="store_true", help="Skip clustering stage")
    args = parser.parse_args()

    if args.interval_hours < 1:
        raise SystemExit("--interval-hours must be >= 1")
    if args.run_at:
        _parse_run_at(args.run_at)

    def run_if_due() -> bool:
        if args.run_at:
            due, latest, due_cutoff = _due_for_local_schedule(args.run_at, args.timezone)
        else:
            due, latest = _due_for_refresh(args.interval_hours)
            due_cutoff = None
        if args.force:
            due = True
        if due:
            if latest is None:
                print("No prior scoring run found; running refresh now.")
            elif due_cutoff is not None:
                print(
                    f"Latest scoring run at {latest.isoformat()} UTC; "
                    f"daily slot after {due_cutoff.isoformat()} UTC is due. Running refresh now."
                )
            else:
                print(f"Latest scoring run at {latest.isoformat()} UTC; running refresh now.")
            _run_refresh(
                only_llm_errors=args.only_llm_errors,
                skip_auto_feedback=args.skip_auto_feedback,
                auto_feedback_low_confidence=args.auto_feedback_low_confidence,
                skip_cluster=args.skip_cluster,
            )
            print("Refresh complete.")
            return True

        if due_cutoff is not None:
            print(
                f"Refresh not due yet for {args.run_at} {args.timezone}; "
                "skipping this cycle."
            )
            return False
        print("Refresh not due yet; skipping this cycle.")
        return False

    run_if_due()
    if args.once or not args.loop:
        return

    while True:
        # Poll every 5 minutes and run when the daily interval becomes due.
        time.sleep(300)
        run_if_due()


if __name__ == "__main__":
    main()
