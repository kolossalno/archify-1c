"""Evidence graph schema constants and invariant checks."""

from __future__ import annotations

SCHEMA_VERSION = "1.0"

CONFIDENCE_LEVELS = ("confirmed", "inferred", "unresolved")
EDGE_KINDS = (
    "calls",
    "subscribes",
    "writes",
    "reads",
    "handlesRoute",
    "runsOnSchedule",
    "intercepts",
    "declaresMovement",
    "queriesTable",
    "exchangeContent",
    "bspMechanism",
    "usesDefinedType",
    "hasProcedure",
    "publishesWebService",
)
NODE_KINDS = (
    "Catalog",
    "Document",
    "InformationRegister",
    "AccumulationRegister",
    "AccountingRegister",
    "CalculationRegister",
    "CommonModule",
    "EventSubscription",
    "HTTPService",
    "WebService",
    "ScheduledJob",
    "ExchangePlan",
    "BusinessProcess",
    "Task",
    "DefinedType",
    "Role",
    "Subsystem",
    "Enum",
    "Report",
    "DataProcessor",
    "Constant",
    "ChartOfCharacteristicTypes",
    "ChartOfAccounts",
    "ChartOfCalculationTypes",
    "DocumentJournal",
    "CommonForm",
    "CommonCommand",
    "httpRoute",
    "webServiceOperation",
    "procedure",
    "module",
    "extensionInterceptor",
    "dynamicCall",
    "unresolved",
    "externalSystem",
)


def node_ids(graph: dict) -> set[str]:
    ids: set[str] = set()
    for key in ("objects", "modules", "procedures"):
        for item in graph.get(key, []) or []:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                ids.add(item["id"])
    return ids


def check_graph(graph: dict) -> tuple[dict, list[dict]]:
    """Validate graph structure and invariants.

    Returns {"valid": bool, "errors": [...], "stats": {...}}. Errors are
    structured dicts with code, message, itemId?.
    """
    errors: list[dict] = []

    def err(code: str, message: str, item_id: str | None = None) -> None:
        item = {"code": code, "message": message}
        if item_id:
            item["itemId"] = item_id
        errors.append(item)

    if not isinstance(graph, dict):
        return {
            "valid": False,
            "errors": [{"code": "not_object", "message": "Граф должен быть JSON-объектом"}],
            "stats": {},
        }

    for key in (
        "schemaVersion",
        "configuration",
        "objects",
        "modules",
        "procedures",
        "edges",
        "omissions",
    ):
        if key not in graph:
            err("missingField", f"Отсутствует обязательное поле {key}")

    if graph.get("schemaVersion") != SCHEMA_VERSION:
        err(
            "schemaVersion",
            f"Ожидается schemaVersion={SCHEMA_VERSION}, получено {graph.get('schemaVersion')!r}",
        )

    conf = graph.get("configuration")
    if not isinstance(conf, dict):
        err("configuration", "configuration должен быть объектом")
    else:
        for key in ("name", "root", "analysisScope"):
            if key not in conf:
                err("configurationField", f"В configuration отсутствует поле {key}")
        scope = conf.get("analysisScope")
        if isinstance(scope, dict):
            if scope.get("mode") not in ("full", "scoped"):
                err(
                    "analysisScope",
                    "analysisScope.mode должен быть full или scoped",
                )

    for key in ("objects", "modules", "procedures", "edges", "omissions"):
        if key in graph and not isinstance(graph[key], list):
            err("type", f"Поле {key} должно быть массивом")

    if any(
        e.get("code") in (
            "not_object", "missingField", "type", "configuration",
            "configurationField", "analysisScope",
        )
        for e in errors
    ):
        return {"valid": False, "errors": errors, "stats": {}}

    # unique ids per node collection and across node collections
    all_ids: set[str] = set()
    for key in ("objects", "modules", "procedures"):
        seen: set[str] = set()
        for item in graph[key]:
            if not isinstance(item, dict):
                err("nodeType", f"Элемент {key} должен быть объектом")
                continue
            node_id = item.get("id")
            if not isinstance(node_id, str) or not node_id:
                err("nodeId", f"Узел в {key} без id")
                continue
            if node_id in seen:
                err("duplicateId", f"Дублирующийся id узла: {node_id}", node_id)
            seen.add(node_id)
            if node_id in all_ids:
                err("duplicateGlobalId", f"id узла повторяется в разных коллекциях: {node_id}", node_id)
            all_ids.add(node_id)
            evs = item.get("evidence")
            if evs is not None and not isinstance(evs, list):
                err("evidenceType", f"evidence узла {node_id} должен быть массивом", node_id)

    ids = node_ids(graph)
    omissions = graph.get("omissions", [])
    omission_edge_ids: set[str] = set()
    for om in omissions:
        if isinstance(om, dict):
            if om.get("edgeId"):
                omission_edge_ids.add(str(om["edgeId"]))
            if not om.get("kind") or not om.get("reason"):
                err("omissionFields", "Элемент omissions должен содержать kind и reason")

    seen_edges: set[str] = set()
    for edge in graph.get("edges", []):
        if not isinstance(edge, dict):
            err("edgeType", "Элемент edges должен быть объектом")
            continue
        eid = edge.get("id")
        if not isinstance(eid, str) or not eid:
            err("edgeId", "Ребро без id")
            continue
        if eid in seen_edges:
            err("duplicateEdgeId", f"Дублирующийся id ребра: {eid}", eid)
        seen_edges.add(eid)
        for end in ("from", "to"):
            if edge.get(end) not in ids:
                err("danglingEdge", f"Ребро {eid} ссылается на неизвестный узел {end}={edge.get(end)!r}", eid)
        kind = edge.get("kind")
        if kind not in EDGE_KINDS:
            err("edgeKind", f"Ребро {eid} имеет неизвестный kind={kind!r}", eid)
        confidence = edge.get("confidence")
        if confidence not in CONFIDENCE_LEVELS:
            err("confidence", f"Ребро {eid} имеет недопустимый confidence={confidence!r}", eid)
        evs = edge.get("evidence")
        if not isinstance(evs, list):
            err("edgeEvidenceType", f"evidence ребра {eid} должен быть массивом", eid)
            evs = []
        if confidence == "confirmed":
            if not evs:
                err("confirmedWithoutEvidence", f"Подтверждённое ребро {eid} не содержит доказательств", eid)
            else:
                for ev in evs:
                    if not isinstance(ev, dict) or not ev.get("file"):
                        err("evidenceFile", f"Доказательство ребра {eid} не содержит file", eid)
                        break
        if confidence == "unresolved":
            if eid not in omission_edge_ids and not any(
                isinstance(om, dict)
                and om.get("edgeId") in (None, eid)
                and om.get("from") == edge.get("from")
                and om.get("to") == edge.get("to")
                and om.get("kind") == edge.get("kind")
                for om in omissions
            ):
                err("unresolvedNotOmitted", f"Неразрешённое ребро {eid} отсутствует в omissions", eid)

    stats = {
        "objects": len(graph["objects"]),
        "modules": len(graph["modules"]),
        "procedures": len(graph["procedures"]),
        "edges": len(graph["edges"]),
        "omissions": len(graph["omissions"]),
        "confirmed": sum(1 for e in graph["edges"] if e.get("confidence") == "confirmed"),
        "inferred": sum(1 for e in graph["edges"] if e.get("confidence") == "inferred"),
        "unresolved": sum(1 for e in graph["edges"] if e.get("confidence") == "unresolved"),
    }
    return {"valid": not errors, "errors": errors, "stats": stats}
