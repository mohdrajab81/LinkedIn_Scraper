from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


def load_checkpoint(checkpoint_file: str) -> dict[str, dict[str, Any]]:
    path = Path(checkpoint_file)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        return {}
    return {}


def save_checkpoint(checkpoint_file: str, progress: dict[str, dict[str, Any]]) -> None:
    path = Path(checkpoint_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")


def merge_with_existing_output(new_df: pd.DataFrame, output_file: str, write_mode: str = "overwrite",
                               dedupe: bool = True) -> tuple[pd.DataFrame, int]:
    if write_mode == "overwrite" or not Path(output_file).exists():
        merged = new_df.copy()
        if dedupe:
            subset = ["Link"] if "Link" in merged.columns else None
            merged = merged.drop_duplicates(subset=subset, keep="first")
        return merged, 0

    try:
        existing = pd.read_excel(output_file)
    except Exception:
        existing = pd.DataFrame()

    before = len(existing)
    combined = pd.concat([existing, new_df], ignore_index=True)
    if dedupe:
        if "Link" in combined.columns:
            combined = combined.drop_duplicates(subset=["Link"], keep="first")
        else:
            key_cols = [c for c in ["Title", "Company", "Location"] if c in combined.columns]
            if key_cols:
                combined = combined.drop_duplicates(subset=key_cols, keep="first")
            else:
                combined = combined.drop_duplicates(keep="first")
    return combined, before


def save_output_excel(df: pd.DataFrame, output_file: str) -> str:
    try:
        Path(output_file).parent.mkdir(parents=True, exist_ok=True)
        df.to_excel(output_file, index=False)
        return output_file
    except PermissionError:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        p = Path(output_file)
        fallback = str(p.with_name(f"{p.stem}_{stamp}{p.suffix or '.xlsx'}"))
        df.to_excel(fallback, index=False)
        return fallback


def save_output_json(payload: dict[str, Any], output_file: str) -> str:
    path = Path(output_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)
    except PermissionError:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        fallback = path.with_name(f"{path.stem}_{stamp}{path.suffix or '.json'}")
        fallback.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(fallback)
