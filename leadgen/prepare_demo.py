"""One-command runner for the leadgen interview prototype."""

from __future__ import annotations

import argparse
import subprocess
import sys


def run_module(module_name: str, module_args: list[str]) -> None:
    command = [sys.executable, "-m", module_name, *module_args]
    subprocess.run(command, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare the leadgen demo data and run scoring.")
    parser.add_argument("--pdf", metavar="PATH", help="Optional PDF to ingest before scoring")
    parser.add_argument("--hubspot-csv", metavar="PATH", help="Optional HubSpot contacts CSV export")
    parser.add_argument("--assets-dir", help="Override the local demo assets directory")
    parser.add_argument("--skip-web", action="store_true", help="Skip scraping public web sources")
    parser.add_argument("--skip-local", action="store_true", help="Skip local demo assets")
    parser.add_argument("--ingest-only", action="store_true", help="Only ingest sources; do not score leads")
    parser.add_argument("--skip-auto-feedback", action="store_true", help="Skip automatic feedback tagging after scoring")
    parser.add_argument(
        "--auto-feedback-low-confidence",
        action="store_true",
        help="Also auto-tag low-confidence scores as thumbs_down",
    )
    parser.add_argument("--skip-cluster", action="store_true", help="Skip lead clustering after scoring")
    args = parser.parse_args()

    ingest_args: list[str] = []
    if args.pdf:
        ingest_args.extend(["--pdf", args.pdf])
    if args.hubspot_csv:
        ingest_args.extend(["--hubspot-csv", args.hubspot_csv])
    if args.assets_dir:
        ingest_args.extend(["--assets-dir", args.assets_dir])
    if args.skip_web:
        ingest_args.append("--skip-web")
    if args.skip_local:
        ingest_args.append("--skip-local")

    run_module("leadgen.ingest_sources", ingest_args)

    if not args.ingest_only:
        run_module("leadgen.score_leads", [])
        if not args.skip_auto_feedback:
            auto_feedback_args: list[str] = []
            if args.auto_feedback_low_confidence:
                auto_feedback_args.append("--apply-low-confidence")
            run_module("leadgen.auto_feedback", auto_feedback_args)
        if not args.skip_cluster:
            run_module("leadgen.cluster_leads", [])


if __name__ == "__main__":
    main()
