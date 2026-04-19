from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RuntimeSettings:
    scrape_target: str
    source_url: str
    output_file: str
    write_mode: str
    dedupe: bool
    limit: int | None
    max_pages: int | None
    resume: bool
    checkpoint_file: str
    profile_dir: str
    headless: bool
    open_dashboard: bool
    dashboard_file: str
    dashboard_port: int
    profile_url: str
    profile_output_file: str
    verbose: bool = False
