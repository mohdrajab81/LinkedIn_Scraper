from __future__ import annotations

import argparse
import os
from pathlib import Path

from .constants import (
    CHROME_PROFILE_DIR,
    DEFAULT_CHECKPOINT_FILE,
    DEFAULT_DASHBOARD_FILE,
    DEFAULT_DASHBOARD_PORT,
    DEFAULT_OUTPUT_FILE,
    DEFAULT_PROFILE_OUTPUT_FILE,
    DEFAULT_PROFILE_URL,
    PROJECT_ROOT,
    DEFAULT_SOURCE_URL,
    DEFAULT_WRITE_MODE,
)
from .models import RuntimeSettings


def prompt_text(label: str, default: str) -> str:
    raw = input(f"{label} [{default}]: ").strip()
    return raw if raw else default


def prompt_int_or_none(label: str, default: int | None = None) -> int | None:
    shown = "" if default is None else str(default)
    while True:
        raw = input(f"{label} [{shown}]: ").strip()
        if not raw:
            return default
        if raw.isdigit() and int(raw) > 0:
            return int(raw)
        print("Please enter a positive integer or leave blank.")


def prompt_bool(label: str, default: bool = True) -> bool:
    suffix = "Y/n" if default else "y/N"
    raw = input(f"{label} ({suffix}): ").strip().lower()
    if not raw:
        return default
    return raw in {"y", "yes", "1", "true"}


def prompt_choice(label: str, choices: list[str], default: str) -> str:
    options = "/".join(choices)
    while True:
        raw = input(f"{label} ({options}) [{default}]: ").strip().lower()
        if not raw:
            return default
        if raw in choices:
            return raw
        print(f"Please choose one of: {options}")


def normalize_project_path(path_value: str) -> str:
    expanded = Path(os.path.expandvars(path_value)).expanduser()
    if not expanded.is_absolute():
        expanded = PROJECT_ROOT / expanded
    return str(expanded.resolve())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scrape LinkedIn jobs and export structured results to Excel."
    )
    parser.add_argument("--target", choices=["jobs", "profile"], default=None,
                        help="What to scrape: saved jobs or your profile.")
    parser.add_argument("--source", default=None, help="Start URL to scrape.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum number of unique jobs to process.")
    parser.add_argument("--output", default=None, help="Output Excel filename.")
    parser.add_argument("--mode", choices=["overwrite", "append"], default=None, help="Write mode for output file.")
    parser.add_argument("--dedupe", dest="dedupe", action="store_true",
                        help="Remove duplicates in final output (recommended).")
    parser.add_argument("--no-dedupe", dest="dedupe", action="store_false",
                        help="Keep duplicates in final output.")
    parser.add_argument("--resume", dest="resume", action="store_true",
                        help="Resume from checkpoint file if available.")
    parser.add_argument("--no-resume", dest="resume", action="store_false",
                        help="Disable resume/checkpoint behavior.")
    parser.add_argument("--checkpoint-file", default=None, help="Checkpoint JSON path used with resume.")
    parser.add_argument("--profile-dir", default=None, help="Chrome user data dir for persistent LinkedIn session.")
    parser.add_argument("--headless", dest="headless", action="store_true", help="Run Chrome in headless mode.")
    parser.add_argument("--no-headless", dest="headless", action="store_false", help="Run Chrome with visible UI.")
    parser.add_argument("--max-pages", type=int, default=None, help="Maximum number of listing pages to scrape.")
    parser.add_argument("--open-dashboard", dest="open_dashboard", action="store_true",
                        help="Open Streamlit dashboard automatically when scraping completes.")
    parser.add_argument("--no-open-dashboard", dest="open_dashboard", action="store_false",
                        help="Do not open dashboard automatically after scraping.")
    parser.add_argument("--dashboard-file", default=None, help="Dashboard script path (default: dashboard.py).")
    parser.add_argument("--dashboard-port", type=int, default=None, help="Dashboard port (default: 8501).")
    parser.add_argument("--profile-url", default=None, help="Profile URL to export (default: /in/me/).")
    parser.add_argument("--profile-output", default=None, help="Output JSON filename for profile export.")
    parser.add_argument("--no-prompt", action="store_true",
                        help="Disable interactive prompts for missing settings.")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logs.")
    parser.set_defaults(resume=None, headless=None, dedupe=None, open_dashboard=None)
    return parser.parse_args()


def resolve_runtime_settings(args: argparse.Namespace) -> RuntimeSettings:
    interactive = not args.no_prompt

    scrape_target = args.target or "jobs"
    source_url = args.source or DEFAULT_SOURCE_URL
    output_file = args.output or DEFAULT_OUTPUT_FILE
    write_mode = args.mode or DEFAULT_WRITE_MODE
    limit = args.limit
    max_pages = args.max_pages
    resume = True if args.resume is None else args.resume
    dedupe = True if args.dedupe is None else args.dedupe
    checkpoint_file = args.checkpoint_file or DEFAULT_CHECKPOINT_FILE
    profile_dir = args.profile_dir or CHROME_PROFILE_DIR
    headless = False if args.headless is None else args.headless
    open_dashboard = True if args.open_dashboard is None else args.open_dashboard
    dashboard_file = args.dashboard_file or DEFAULT_DASHBOARD_FILE
    dashboard_port = args.dashboard_port or DEFAULT_DASHBOARD_PORT
    profile_url = args.profile_url or DEFAULT_PROFILE_URL
    profile_output_file = args.profile_output or DEFAULT_PROFILE_OUTPUT_FILE

    if interactive:
        print("\n--- Scraper Settings ---")
        scrape_target = prompt_choice("Scrape target", ["jobs", "profile"], scrape_target)
        if scrape_target == "jobs":
            source_url = prompt_text("Source URL", source_url)
            output_file = prompt_text("Output file (.xlsx)", output_file)
            write_mode = prompt_choice("Write mode", ["overwrite", "append"], write_mode)
            dedupe = prompt_bool("Detect/remove duplicates?", dedupe)
            limit = prompt_int_or_none("Job limit (blank = all)", limit)
            max_pages = prompt_int_or_none("Max pages (blank = all)", max_pages)
            resume = prompt_bool("Enable resume/checkpoint?", resume)
            if resume:
                checkpoint_file = prompt_text("Checkpoint file", checkpoint_file)
        else:
            profile_url = prompt_text("Profile URL", profile_url)
            profile_output_file = prompt_text("Output file (.json)", profile_output_file)
        headless = prompt_bool("Run headless browser?", headless)
        if scrape_target == "jobs":
            open_dashboard = prompt_bool("Open dashboard automatically when done?", open_dashboard)
            if open_dashboard:
                dashboard_file = prompt_text("Dashboard file", dashboard_file)
                dashboard_port = prompt_int_or_none("Dashboard port", dashboard_port) or DEFAULT_DASHBOARD_PORT

    return RuntimeSettings(
        scrape_target=scrape_target,
        source_url=source_url,
        output_file=normalize_project_path(output_file),
        write_mode=write_mode,
        dedupe=dedupe,
        limit=limit,
        max_pages=max_pages,
        resume=resume,
        checkpoint_file=normalize_project_path(checkpoint_file),
        profile_dir=normalize_project_path(profile_dir),
        headless=headless,
        open_dashboard=open_dashboard,
        dashboard_file=normalize_project_path(dashboard_file),
        dashboard_port=dashboard_port,
        profile_url=profile_url,
        profile_output_file=normalize_project_path(profile_output_file),
        verbose=bool(args.verbose),
    )


def validate_args(args: argparse.Namespace) -> None:
    if args.limit is not None and args.limit <= 0:
        raise SystemExit("--limit must be a positive integer.")
    if args.max_pages is not None and args.max_pages <= 0:
        raise SystemExit("--max-pages must be a positive integer.")
    if args.dashboard_port is not None and args.dashboard_port <= 0:
        raise SystemExit("--dashboard-port must be a positive integer.")
