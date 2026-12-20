"""Lightweight streaming BSL lexer/analyzer.

It is intentionally not a full parser: it masks comments and string literals,
finds procedures/functions and scans code tokens for calls, register access,
dynamic calls and extension interception annotations. String literals are
kept separately so query table references can be reported with the query
text as evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .util import make_snippet

IDENT = r"[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё0-9_]*"

PROC_RE = re.compile(
    r"(?im)^[ \t]*(Процедура|Функция|Procedure|Function)\s+(" + IDENT + r")\s*\("
)
END_RE = re.compile(
    r"(?im)^[ \t]*(КонецПроцедуры|КонецФункции|EndProcedure|EndFunction)\b"
)
ANNOTATION_RE = re.compile(
    r"(?im)^[ \t]*&\s*(Перед|После|Вместо|ИзменениеИКонтроль|Before|After|Instead|ChangeAndValidate)\s*\(\s*\"([^\"]*)\"\s*\)"
)
CALL_RE = re.compile(r"(?<![.\w])(" + IDENT + r")\s*\.\s*(" + IDENT + r")\s*\(")
MOV_RE = re.compile(r"(?<![\w.])Движения\s*\.\s*(" + IDENT + r")")
REG_MANAGER_RE = re.compile(
    r"(?<![\w.])Регистры(Сведений|Накопления|Бухгалтерии|Расчета)\s*\.\s*("
    + IDENT
    + r")\s*\.\s*("
    + IDENT
    + r")\s*\("
)
DYNAMIC_RE = re.compile(r"(?<![\w.])(Выполнить|Вычислить)\s*\(")
QUERY_REG_RE = re.compile(
    r"(?<![\w.])Регистр(Сведений|Накопления|Бухгалтерии|Расчета)\s*\.\s*(" + IDENT + r")"
)
BSP_USAGE_RE = re.compile(r"БСП|БиблиотекаСтандартныхПодсистем", re.IGNORECASE)

REGISTER_KIND = {
    "Сведений": "InformationRegister",
    "Накопления": "AccumulationRegister",
    "Бухгалтерии": "AccountingRegister",
    "Расчета": "CalculationRegister",
}

ANNOTATION_KIND = {
    "Перед": "before",
    "После": "after",
    "Вместо": "instead",
    "ИзменениеИКонтроль": "changeAndValidate",
    "Before": "before",
    "After": "after",
    "Instead": "instead",
    "ChangeAndValidate": "changeAndValidate",
}


@dataclass
class Procedure:
    name: str
    kind: str
    line_start: int
    line_end: int
    annotations: list[dict] = field(default_factory=list)


def _mask_and_collect_strings(text: str):
    """Return (masked_code_chars, strings).

    Comments become spaces; string literals become spaces (quotes included)
    so no code regex can fire inside them. Newlines are always preserved.
    Each string token: {content, start_line, end_line}.
    """
    chars = list(text)
    n = len(chars)
    out = list(chars)
    strings: list[dict] = []
    i = 0
    line = 1
    state = "code"
    start_line = 1
    buf: list[str] = []

    def blank(pos: int):
        if out[pos] not in ("\n", "\r"):
            out[pos] = " "

    while i < n:
        ch = chars[i]
        if state == "code":
            if ch == "/" and i + 1 < n and chars[i + 1] == "/":
                blank(i)
                i += 1
                if i < n:
                    blank(i)
                state = "comment"
                i += 1
                continue
            if ch == '"':
                # opening quote
                blank(i)
                state = "string"
                start_line = line
                buf = []
                i += 1
                continue
            if ch == "\n":
                line += 1
            i += 1
        elif state == "comment":
            if ch in ("\n", "\r"):
                state = "code"
                if ch == "\n":
                    line += 1
                i += 1
                continue
            blank(i)
            i += 1
        else:  # string
            if ch == '"':
                if i + 1 < n and chars[i + 1] == '"':
                    # escaped quote inside 1C string
                    buf.append('"')
                    blank(i)
                    blank(i + 1)
                    i += 2
                    continue
                # closing quote
                blank(i)
                strings.append(
                    {"content": "".join(buf), "start_line": start_line, "end_line": line}
                )
                state = "code"
                i += 1
                continue
            if ch == "\n":
                line += 1
            buf.append(ch)
            blank(i)
            i += 1
    return "".join(out), strings


def _owner_for_line(line: int, procedures: list[Procedure]) -> str | None:
    for proc in procedures:
        if proc.line_start <= line <= proc.line_end:
            return proc.name
    return None


def analyze_bsl(text: str, module_qualified_name: str) -> dict:
    """Analyze BSL source text.

    Returns procedures, annotations, calls, registerWrites, registerReads,
    dynamicCalls and strings summary. All line numbers are 1-based.
    """
    lines = text.splitlines()
    code, strings = _mask_and_collect_strings(text)

    procedures: list[Procedure] = []
    proc_matches = list(PROC_RE.finditer(code))
    ends = list(END_RE.finditer(code))
    for m in proc_matches:
        start_line = code.count("\n", 0, m.start()) + 1
        end_line = code.count("\n", 0, m.end()) + 1
        for e in ends:
            if e.start() > m.end():
                end_line = code.count("\n", 0, e.end()) + 1
                break
        else:
            end_line = len(lines)
        kind = "function" if m.group(1).lower() in ("функция", "function") else "procedure"
        procedures.append(Procedure(m.group(2), kind, start_line, end_line))

    # annotations from original text; attach to procedure starting on/after line
    annotations: list[dict] = []
    orig_lines = lines
    for idx, raw in enumerate(orig_lines, 1):
        m = ANNOTATION_RE.search(raw)
        if not m:
            continue
        raw_kind = m.group(1)
        target = m.group(2)
        proc_name = None
        for proc in procedures:
            if proc.line_start >= idx:
                # annotations belong to the nearest procedure that follows
                if proc_name is None or proc.line_start < next(
                    (p.line_start for p in procedures if p.name == proc_name), 10**9
                ):
                    proc_name = proc.name
            if proc.line_start == idx:
                proc_name = proc.name
                break
        # better: choose procedure with smallest line_start >= idx
        following = [p for p in procedures if p.line_start >= idx]
        if following:
            proc_name = min(following, key=lambda p: p.line_start).name
            for p in procedures:
                if p.name == proc_name and p.line_start - idx <= 3:
                    p.annotations.append(
                        {
                            "kind": ANNOTATION_KIND[raw_kind],
                            "rawKind": raw_kind,
                            "target": target,
                            "line": idx,
                        }
                    )
                    break
        annotations.append(
            {
                "kind": ANNOTATION_KIND[raw_kind],
                "rawKind": raw_kind,
                "target": target,
                "line": idx,
                "procedure": proc_name,
                "snippet": make_snippet(orig_lines, idx, min(len(orig_lines), idx + 2)),
            }
        )

    code_lines = code.splitlines()
    calls: list[dict] = []
    register_writes: list[dict] = []
    register_reads: list[dict] = []
    dynamic_calls: list[dict] = []

    for lineno, cl in enumerate(code_lines, 1):
        if not cl.strip():
            continue
        owner = _owner_for_line(lineno, procedures)
        snippet = make_snippet(lines, lineno)
        for m in CALL_RE.finditer(cl):
            calls.append(
                {
                    "module": m.group(1),
                    "method": m.group(2),
                    "line": lineno,
                    "owner": owner,
                    "snippet": snippet,
                }
            )
        for m in MOV_RE.finditer(cl):
            register_writes.append(
                {
                    "register": m.group(1),
                    "line": lineno,
                    "owner": owner,
                    "mechanism": "Движения",
                    "snippet": snippet,
                }
            )
        for m in REG_MANAGER_RE.finditer(cl):
            rkind, rname, method = m.group(1), m.group(2), m.group(3)
            item = {
                "register": rname,
                "registerKind": REGISTER_KIND[rkind],
                "line": lineno,
                "owner": owner,
                "mechanism": f"Регистры{rkind}.{method}",
                "method": method,
                "snippet": snippet,
            }
            if method.startswith("Создать"):
                register_writes.append(item)
            else:
                register_reads.append(item)
        for m in DYNAMIC_RE.finditer(cl):
            dynamic_calls.append(
                {
                    "name": m.group(1),
                    "line": lineno,
                    "owner": owner,
                    "snippet": snippet,
                }
            )

    # Query string references -> reads. Use the line where the string starts.
    for token in strings:
        content = token["content"]
        if "Регистр" not in content:
            continue
        for m in QUERY_REG_RE.finditer(content):
            rkind, rname = m.group(1), m.group(2)
            lineno = token["start_line"]
            owner = _owner_for_line(lineno, procedures)
            register_reads.append(
                {
                    "register": rname,
                    "registerKind": REGISTER_KIND[rkind],
                    "line": lineno,
                    "owner": owner,
                    "mechanism": "query",
                    "snippet": make_snippet(lines, token["start_line"], token["end_line"]),
                }
            )

    return {
        "module": module_qualified_name,
        "lineCount": len(lines),
        "procedures": [
            {
                "name": p.name,
                "kind": p.kind,
                "lineStart": p.line_start,
                "lineEnd": p.line_end,
                "annotations": p.annotations,
            }
            for p in procedures
        ],
        "annotations": annotations,
        "calls": calls,
        "registerWrites": register_writes,
        "registerReads": register_reads,
        "dynamicCalls": dynamic_calls,
        "strings": [
            {"text": s["content"], "startLine": s["start_line"], "endLine": s["end_line"]}
            for s in strings
        ],
        "lines": lines,
    }
