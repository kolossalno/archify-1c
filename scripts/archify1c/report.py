"""Human-readable report generation (EVIDENCE.md, OMISSIONS.md, TRACE.json)."""

from __future__ import annotations

import os

from .util import read_json, write_json


def configuration_context_lines(graph: dict) -> list[str]:
    cfg = graph.get("configuration", {})
    scope = cfg.get("analysisScope", {}) or {}
    extensions = cfg.get("extensions") or []
    lines = [
        f"- Конфигурация: `{cfg.get('name', '')}`",
        f"- Версия: `{cfg.get('version') or 'не указана'}`",
        f"- Режим совместимости: `{cfg.get('compatibilityMode') or 'не указан'}`",
        f"- Скрипт: `{cfg.get('scriptVariant') or 'не указан'}`",
    ]
    if extensions:
        lines.append("- Расширения: " + ", ".join(f"`{e}`" for e in extensions))
    else:
        lines.append(
            "- Расширения отсутствуют (перехватчики расширений не анализировались)"
        )
    mode = scope.get("mode", "full")
    focus = scope.get("focus")
    depth = scope.get("depth")
    if mode == "scoped":
        lines.append(
            f"- Область анализа: выборочная; фокус `{focus or ''}`; глубина вызовов `{depth if depth is not None else 'не ограничена'}`"
        )
    else:
        lines.append("- Область анализа: полная (все проиндексированные объекты выгрузки)")
    if graph.get("schemaVersion"):
        lines.append(f"- Версия схемы графа: `{graph['schemaVersion']}`")
    lines.append(
        "- Характер анализа: статический; подтверждённые связи опираются на исходники, "
        "предположения и непроанализированные ветви перечислены в `OMISSIONS.md`"
    )
    return lines


def _edge_lines(graph: dict) -> list[str]:
    lines: list[str] = []
    for edge in graph.get("edges", []):
        lines.append(
            f"### `{edge['id']}`\n"
            f"- Связь: `{edge['from']}` → `{edge['to']}`\n"
            f"- Тип: `{edge['kind']}`; достоверность: **{edge['confidence']}**"
            + (f"; примечание: {edge.get('note')}" if edge.get("note") else "")
        )
        if edge.get("bsp"):
            lines.append(
                f"- БСП: роль `{edge['bsp'].get('role')}`, версия справочника "
                f"`{edge['bsp'].get('version')}`, проверено: `{edge['bsp'].get('verified')}`"
            )
        for ev in edge.get("evidence", []):
            parts = [f"файл `{ev.get('file')}`"]
            if ev.get("xmlPath"):
                parts.append(f"XML `{ev['xmlPath']}`")
            if ev.get("lines"):
                parts.append(f"строки {ev['lines']['from']}–{ev['lines']['to']}")
            lines.append("- Доказательство: " + ", ".join(parts))
            if ev.get("snippet"):
                lines.append("```bsl\n" + str(ev["snippet"]) + "\n```")
        lines.append("")
    return lines


def render_evidence(graph: dict) -> str:
    cfg = graph.get("configuration", {})
    edges = graph.get("edges", [])
    confirmed = [e for e in edges if e.get("confidence") == "confirmed"]
    inferred = [e for e in edges if e.get("confidence") == "inferred"]
    unresolved = [e for e in edges if e.get("confidence") == "unresolved"]
    lines = ["# EVIDENCE — граф доказательств archify-1c", ""]
    lines.extend(configuration_context_lines(graph))
    lines.append("")
    lines.append("## Сводка")
    lines.append("")
    lines.append(f"- Объектов в графе: {len(graph.get('objects', []))}")
    lines.append(f"- Модулей: {len(graph.get('modules', []))}")
    lines.append(f"- Процедур/функций: {len(graph.get('procedures', []))}")
    lines.append(
        f"- Связей: {len(edges)} (подтверждённых: {len(confirmed)}, "
        f"предполагаемых: {len(inferred)}, неразрешённых: {len(unresolved)})"
    )
    lines.append(f"- Пропусков (omissions): {len(graph.get('omissions', []))}")
    lines.append("")
    lines.append("## Подтверждённые связи")
    lines.append("")
    if confirmed:
        # render only confirmed edges
        sub = {"configuration": cfg, "edges": confirmed}
        lines.extend(_edge_lines(sub))
    else:
        lines.append("Подтверждённых связей нет.")
        lines.append("")
    if inferred or unresolved:
        lines.append("## Предполагаемые и неразрешённые связи")
        lines.append("")
        rest = inferred + unresolved
        sub = {"configuration": cfg, "edges": rest}
        lines.extend(_edge_lines(sub))
    lines.append("## Процедуры")
    lines.append("")
    if graph.get("procedures"):
        for proc in graph.get("procedures", []):
            ev = proc.get("evidence") or [{}]
            loc = ev[0].get("file", "")
            lines.append(
                f"- `{proc.get('qualifiedModule')}.{proc.get('name')}` — {loc}, "
                f"строки {proc.get('lineStart')}–{proc.get('lineEnd')}"
            )
    else:
        lines.append("Процедуры не анализировались (режим метаданных или пустой результат).")
    lines.append("")
    return "\n".join(lines) + "\n"


def render_omissions(graph: dict) -> str:
    cfg = graph.get("configuration", {})
    omissions = graph.get("omissions", [])
    lines = ["# OMISSIONS — пробелы и ограничения анализа", ""]
    lines.extend(configuration_context_lines(graph))
    lines.append("")
    lines.append("## Правила чтения")
    lines.append("")
    lines.append(
        "- Всё, что не подтверждено статическим доказательством, не должно выглядеть "
        "на диаграмме как факт."
    )
    lines.append(
        "- Операции `WebServices` (SOAP) в v1 только индексируются; их связи не трассируются."
    )
    lines.append(
        "- Динамические вызовы (`Выполнить`, `Вычислить`) не превращаются в угаданные связи."
    )
    lines.append(
        "- При выборочном анализе ветви вне фокуса и глубины перечисляются ниже."
    )
    lines.append("")
    lines.append(f"## Всего пропусков: {len(omissions)}")
    lines.append("")
    if not omissions:
        lines.append("Пропусков не зафиксировано.")
        lines.append("")
    else:
        for om in omissions:
            title = om.get("kind", "omission")
            lines.append(f"### `{title}`")
            lines.append(f"- Причина: {om.get('reason', '')}")
            for key, label in (
                ("path", "Файл"),
                ("source", "Источник"),
                ("objectId", "Объект"),
                ("operation", "Операция"),
                ("detail", "Детали"),
                ("line", "Строка"),
                ("edgeId", "Ребро"),
            ):
                if om.get(key) not in (None, ""):
                    lines.append(f"- {label}: `{om[key]}`")
            lines.append("")
    return "\n".join(lines) + "\n"


def generate_report(graph: dict, out_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    trace_path = os.path.join(out_dir, "TRACE.json")
    evidence_path = os.path.join(out_dir, "EVIDENCE.md")
    omissions_path = os.path.join(out_dir, "OMISSIONS.md")
    write_json(trace_path, graph)
    with open(evidence_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(render_evidence(graph))
    with open(omissions_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(render_omissions(graph))
    return {
        "trace": trace_path,
        "evidence": evidence_path,
        "omissions": omissions_path,
    }


def report_command(graph_path: str, out_dir: str) -> dict:
    graph = read_json(graph_path)
    return generate_report(graph, out_dir)
