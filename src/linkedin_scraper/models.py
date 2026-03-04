from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RuntimeSettings:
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
    verbose: bool = False
