from __future__ import annotations

from collections.abc import Iterable


def clean_text(value: object) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).strip().split())
    if text.lower() in {"n/a", "na", "none", "null"}:
        return ""
    return text


def short_error_message(exc: Exception) -> str:
    msg = getattr(exc, "msg", None) or str(exc) or exc.__class__.__name__
    first = msg.splitlines()[0].strip()
    return first or exc.__class__.__name__


def first_non_empty(lines: Iterable[str]) -> str:
    for line in lines:
        cleaned = clean_text(line)
        if cleaned:
            return cleaned
    return ""
