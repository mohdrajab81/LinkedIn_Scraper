from __future__ import annotations

import re
from typing import Any

from .constants import (
    ABOUT_JOB_MARKERS,
    APPLY_KW,
    DESC_END_MARKERS,
    EMPLOYMENT_TYPES,
    NOISE_AFTER_PRIMARY,
    SENIORITY_LEVELS,
    TIME_KW,
    TITLE_SENIORITY,
    WORK_TYPES,
)
from .text_utils import clean_text


def infer_seniority_from_title(title: str) -> str:
    title_l = title.lower()
    for keywords, level in TITLE_SENIORITY:
        if any(kw in title_l for kw in keywords):
            return f"{level} (inferred)"
    return "N/A"


def parse_main_text(title: str, main_text: str, infer_seniority: bool = True) -> dict[str, str]:
    lines = [clean_text(ln) for ln in str(main_text).splitlines() if clean_text(ln)]
    title_lower = title.lower().strip()

    result: dict[str, str] = {
        "company": "N/A",
        "location": "N/A",
        "posted_date": "N/A",
        "applicants": "N/A",
        "work_type": "N/A",
        "employment_type": "N/A",
        "seniority": "N/A",
        "job_description": "N/A",
    }

    primary_idx: int | None = None
    for i, line in enumerate(lines):
        if "·" not in line:
            continue
        if not any(kw in line.lower() for kw in TIME_KW):
            continue
        primary_idx = i
        parts = [clean_text(p) for p in line.split("·") if clean_text(p)]
        for part in parts:
            pl = part.lower()
            if result["posted_date"] == "N/A" and any(kw in pl for kw in TIME_KW):
                result["posted_date"] = part
            elif result["applicants"] == "N/A" and any(kw in pl for kw in APPLY_KW):
                result["applicants"] = part
            elif result["location"] == "N/A" and len(part) > 3:
                result["location"] = part
        break

    if primary_idx is not None:
        for j in range(primary_idx - 1, max(-1, primary_idx - 6), -1):
            candidate = lines[j]
            if candidate.lower() != title_lower and len(candidate) > 1:
                result["company"] = candidate
                break

        for line in lines[primary_idx + 1 : primary_idx + 10]:
            ll = line.lower()
            if any(ll.startswith(n) for n in NOISE_AFTER_PRIMARY):
                continue
            if result["work_type"] == "N/A" and ll in WORK_TYPES:
                result["work_type"] = line
            elif result["employment_type"] == "N/A" and ll in EMPLOYMENT_TYPES:
                result["employment_type"] = line
            elif result["seniority"] == "N/A" and ll in SENIORITY_LEVELS:
                result["seniority"] = line

    in_desc = False
    desc_lines: list[str] = []
    for line in lines:
        ll = line.lower()
        if not in_desc and ll in ABOUT_JOB_MARKERS:
            in_desc = True
            continue
        if in_desc:
            if ll in DESC_END_MARKERS or any(ll.startswith(m) for m in DESC_END_MARKERS):
                break
            desc_lines.append(line)

    while desc_lines and desc_lines[-1].lower() in {"… more", "show more", "...more", "more"}:
        desc_lines.pop()
    if desc_lines:
        result["job_description"] = "\n".join(desc_lines)

    if infer_seniority and result["seniority"] == "N/A":
        result["seniority"] = infer_seniority_from_title(title)

    return result


def parse_company_section(text: str) -> tuple[str, str]:
    noise = {"follow", "•", "·", "i'm interested", "need to hire fast?", "try hiring pro", "about the company"}
    lines = [clean_text(ln) for ln in str(text).splitlines() if clean_text(ln)]

    company_size = "N/A"
    industry = "N/A"
    size_idx = None

    for i, line in enumerate(lines):
        ll = line.lower()
        if "employee" in ll and re.search(r"\d", line) and "tenure" not in ll:
            company_size = line
            size_idx = i
            break

    if size_idx is not None:
        for line in reversed(lines[:size_idx]):
            ll = line.lower()
            if (
                ll not in noise
                and not re.search(r"\d", line)
                and len(line) > 5
                and not any(kw in ll for kw in ["follow", "http", "discover", "recruiter", "on linkedin"])
            ):
                industry = line
                break

    return industry, company_size


def parse_where_section(lines: list[str], heading: str) -> list[str]:
    heading_l = heading.lower()
    start = None
    for i, line in enumerate(lines):
        if heading_l in line.lower():
            start = i + 1
            break
    if start is None:
        return []

    section_stops = {
        "where they live",
        "where they studied",
        "where they study",
        "what they do",
        "what they studied",
        "how they got there",
        "search employees by title",
        "associated members",
    }

    items: list[str] = []
    i = start
    while i < min(start + 40, len(lines)):
        line = lines[i]
        ll = line.lower()

        if any(ll.startswith(s) or ll == s for s in section_stops) and i > start:
            break
        if ll in {"+ add", "add", "v"}:
            i += 1
            continue

        m = re.match(r"^(\d[\d,]*)\s+(.{2,})$", line)
        if m:
            items.append(f"{m.group(1)} | {m.group(2)}")
            i += 1
            continue

        if re.match(r"^\d[\d,]*$", line) and i + 1 < len(lines):
            nxt = lines[i + 1]
            if not re.match(r"^\d", nxt) and len(nxt) > 1:
                items.append(f"{line} | {nxt}")
                i += 2
                continue

        i += 1
    return items
