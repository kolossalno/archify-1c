"""Shared helpers for archify-1c tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
FIXTURES = ROOT / "fixtures"
CLI = SCRIPTS / "archify1c.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def run_cli(*args, cwd=None, timeout=120, env=None):
    cmd = [sys.executable, "-X", "utf8", str(CLI), *map(str, args)]
    full_env = os.environ.copy()
    full_env.setdefault("PYTHONIOENCODING", "utf-8")
    if env:
        full_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=full_env,
    )


def parse_cli_output(text: str) -> dict:
    """Merge JSON lines printed by the CLI (summary + performance)."""
    result: dict = {}
    for line in text.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "performance" and isinstance(v, dict):
                    result.update(v)
                else:
                    result[k] = v
    return result


def read_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def find_edges(graph, *, kind=None, confidence=None, frm=None, to=None, note_contains=None):
    out = []
    for e in graph.get("edges", []):
        if kind and e.get("kind") != kind:
            continue
        if confidence and e.get("confidence") != confidence:
            continue
        if frm and e.get("from") != frm:
            continue
        if to and e.get("to") != to:
            continue
        if note_contains and note_contains not in (e.get("note") or ""):
            continue
        out.append(e)
    return out


def omissions_of(graph, kind=None):
    if kind is None:
        return list(graph.get("omissions", []))
    return [o for o in graph.get("omissions", []) if o.get("kind") == kind]


def xml1_path() -> str:
    return os.environ.get("ARCHIFY1C_XML1", r"C:\1CProj\arhify\xml1")
