#!/usr/bin/env python3
"""CLI archify1c: index, trace, report, check for 1C XML dumps."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from archify1c.cache import CacheError  # noqa: E402
from archify1c.files import FileReadError  # noqa: E402
from archify1c.indexer import XmlParseError, index_configuration  # noqa: E402
from archify1c.report import generate_report  # noqa: E402
from archify1c.schema import check_graph  # noqa: E402
from archify1c.tracer import build_trace  # noqa: E402
from archify1c.util import read_json, write_json  # noqa: E402


def _peak_memory_mb() -> float:
    """Peak RSS/working set in MB (Windows) or maxrss (POSIX), without heavy tools."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = PMC()
            counters.cb = ctypes.sizeof(PMC)
            kernel32 = ctypes.windll.kernel32
            psapi = ctypes.windll.psapi
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            handle = kernel32.GetCurrentProcess()
            if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return round(counters.PeakWorkingSetSize / (1024 * 1024), 2)
        else:
            import resource

            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2)
    except Exception:
        return 0.0
    return 0.0


def _emit(payload: dict, stream=None) -> None:
    stream = stream or sys.stdout
    stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    stream.flush()


def _error(code: str, message: str, **extra) -> int:
    payload = {"ok": False, "error": code, "message": message}
    payload.update(extra)
    _emit(payload, sys.stderr)
    return 2 if code in ("invalidXml", "readError", "cacheError") else 1


def cmd_index(args) -> int:
    graph = index_configuration(
        args.root,
        focus=args.focus,
        scope=args.scope,
        metadata_only=not args.with_bsl,
        cache_dir=args.cache,
        depth=args.depth,
    )
    write_json(args.out, graph)
    _emit(
        {
            "ok": True,
            "command": "index",
            "out": os.path.abspath(args.out),
            "objects": len(graph["objects"]),
            "modules": len(graph["modules"]),
            "omissions": len(graph["omissions"]),
            "scope": graph["configuration"]["analysisScope"],
            "stats": graph["configuration"]["stats"],
        }
    )
    return 0


def cmd_trace(args) -> int:
    graph = build_trace(
        args.root,
        focus=args.focus,
        depth=args.depth if args.depth is not None else 2,
        bsp_version=args.bsp_version or "3.1.11",
        reference_bsp_version="3.1.11",
        cache_dir=args.cache,
    )
    write_json(args.out, graph)
    check = check_graph(graph)
    _emit(
        {
            "ok": True,
            "command": "trace",
            "out": os.path.abspath(args.out),
            "objects": len(graph["objects"]),
            "modules": len(graph["modules"]),
            "procedures": len(graph["procedures"]),
            "edges": len(graph["edges"]),
            "omissions": len(graph["omissions"]),
            "schemaValid": check["valid"],
            "schemaErrors": check["errors"],
            "scope": graph["configuration"]["analysisScope"],
        }
    )
    return 0


def cmd_report(args) -> int:
    graph = read_json(args.graph)
    paths = generate_report(graph, args.out_dir)
    _emit(
        {
            "ok": True,
            "command": "report",
            "paths": {k: os.path.abspath(v) for k, v in paths.items()},
            "edgeCount": len(graph.get("edges", [])),
            "omissionCount": len(graph.get("omissions", [])),
        }
    )
    return 0


def cmd_check(args) -> int:
    graph = read_json(args.graph)
    result = check_graph(graph)
    result["ok"] = result["valid"]
    result["command"] = "check"
    _emit(result)
    return 0 if result["valid"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="archify1c",
        description="Индексация и трассировка XML-выгрузки 1С для Archify (только чтение).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_index = sub.add_parser("index", help="Индексация метаданных выгрузки 1С")
    p_index.add_argument("root", help="Корень XML-выгрузки (с Configuration.xml)")
    p_index.add_argument("--out", required=True, help="Файл графа JSON")
    p_index.add_argument("--focus", help="Фокус: Kind.Name или имя объекта")
    p_index.add_argument("--scope", help="Подсистема или объект для выборочной индексации")
    p_index.add_argument(
        "--metadata-only",
        action="store_true",
        default=True,
        help="Только метаданные, без разбора BSL и разметки форм (режим по умолчанию)",
    )
    p_index.add_argument(
        "--with-bsl",
        action="store_true",
        help="Дополнительно разобрать BSL и заполнить процедуры",
    )
    p_index.add_argument("--depth", type=int, default=2, help="Глубина замыкания связей для --focus/--scope")
    p_index.add_argument("--cache", help="Каталог кэша вне корня выгрузки")
    p_index.set_defaults(func=cmd_index)

    p_trace = sub.add_parser("trace", help="Трассировка явных и неявных связей 1С")
    p_trace.add_argument("root", help="Корень XML-выгрузки")
    p_trace.add_argument("--out", required=True, help="Файл графа доказательств JSON")
    p_trace.add_argument("--focus", help="Фокус: объект, маршрут или модуль")
    p_trace.add_argument(
        "--depth",
        type=int,
        default=None,
        help="Глубина вызовов от фокуса (по умолчанию 2 для --focus, без ограничения для полной трассировки)",
    )
    p_trace.add_argument("--cache", help="Каталог кэша вне корня выгрузки")
    p_trace.add_argument(
        "--bsp-version",
        dest="bsp_version",
        default=None,
        help="Версия БСП проекта (справочник подтверждён для 3.1.11)",
    )
    p_trace.set_defaults(func=cmd_trace)

    p_report = sub.add_parser("report", help="Сформировать EVIDENCE.md, OMISSIONS.md и TRACE.json")
    p_report.add_argument("graph", help="Файл графа JSON")
    p_report.add_argument("--out-dir", required=True, help="Каталог отчётов")
    p_report.set_defaults(func=cmd_report)

    p_check = sub.add_parser("check", help="Проверить граф доказательств по схеме и инвариантам")
    p_check.add_argument("graph", help="Файл графа JSON")
    p_check.set_defaults(func=cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    started = time.perf_counter()
    try:
        rc = args.func(args)
    except XmlParseError as exc:
        return _error("invalidXml", str(exc), path=exc.rel, reason=exc.reason)
    except FileReadError as exc:
        return _error("readError", str(exc))
    except CacheError as exc:
        return _error("cacheError", str(exc))
    except LookupError as exc:
        return _error("focusNotFound", str(exc))
    except (OSError, ValueError) as exc:
        return _error("error", str(exc))
    elapsed = time.perf_counter() - started
    sys.stdout.write(
        json.dumps(
            {
                "performance": {
                    "elapsedSeconds": round(elapsed, 3),
                    "peakMemoryMb": _peak_memory_mb(),
                }
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n"
    )
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
