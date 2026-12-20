"""Small shared utilities: XML names, evidence, deterministic JSON."""

from __future__ import annotations

import json
import os
import re
from typing import Iterable

MAX_SNIPPET_LINES = 20
MAX_SNIPPET_CHARS = 2000


def local_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def norm_rel(path: str, root: str) -> str:
    return os.path.relpath(path, root).replace(os.sep, "/")


def make_snippet(lines: list[str], line_from: int, line_to: int | None = None) -> str:
    """Return a bounded source excerpt for 1-based inclusive line numbers."""
    if not lines:
        return ""
    start = max(1, line_from)
    end = min(len(lines), line_to or line_from)
    if end < start:
        end = start
    picked = lines[start - 1 : end]
    if len(picked) > MAX_SNIPPET_LINES:
        picked = picked[:MAX_SNIPPET_LINES] + ["... (сокращено)"]
    text = "\n".join(line.rstrip() for line in picked)
    if len(text) > MAX_SNIPPET_CHARS:
        text = text[: MAX_SNIPPET_CHARS - 3] + "..."
    return text


def evidence(
    file: str,
    *,
    xml_path: str | None = None,
    lines: tuple[int, int] | None = None,
    snippet: str | None = None,
    note: str | None = None,
) -> dict:
    ev: dict = {"file": file.replace("\\", "/")}
    if xml_path:
        ev["xmlPath"] = xml_path
    if lines:
        ev["lines"] = {"from": int(lines[0]), "to": int(lines[1])}
    if snippet:
        ev["snippet"] = snippet
    if note:
        ev["note"] = note
    return ev


def write_json(path: str, data: object) -> None:
    """Write deterministic JSON (UTF-8, LF, trailing newline)."""
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.write("\n")


def read_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def slug(text: str) -> str:
    text = re.sub(r"[^0-9A-Za-zА-Яа-яЁё_.-]+", "_", text)
    return text.strip("_") or "item"


def uniq_preserve(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def sorted_evidence(evs: list[dict]) -> list[dict]:
    return sorted(evs, key=lambda e: json.dumps(e, ensure_ascii=False, sort_keys=True))
