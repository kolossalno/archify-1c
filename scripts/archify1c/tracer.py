"""Tracer of explicit and implicit 1C relationships built on top of the index."""

from __future__ import annotations

import json
import os
from collections import deque

from . import bsl
from .cache import AnalysisCache, ensure_cache_outside_root
from .files import read_text
from .indexer import (
    KIND_TO_DIR,
    REGISTER_KINDS,
    _discover_descriptor_files,
    _parse_metadata_object,
    index_configuration,
    module_id,
    object_id,
    procedure_id,
)
from .util import evidence, make_snippet, sorted_evidence

REFERENCE_BSP_VERSION = "3.1.11"

BSP_PUBLIC_PREFIXES = (
    "ОбщегоНазначения",
    "СтроковыеФункции",
    "ДлительныеОперации",
    "ФоновыеЗадания",
    "Пользователи",
    "Файлы",
    "ФайловаяСистема",
    "РаботаВМоделиСервиса",
    "РаботаСФайлами",
    "ОбменДанными",
    "РегламентныеЗадания",
    "Печать",
    "Отчеты",
    "ОбновлениеИнформационнойБазы",
    "БлокировкаРаботыПользователей",
    "НастройкиПрограммы",
    "ПолнотекстовыйПоиск",
    "ПраваДоступа",
    "УправлениеДоступом",
    "ЭлектроннаяПодпись",
    "БизнесПроцессыИЗадачи",
    "ВерсионированиеОбъектов",
    "Мультиязычность",
    "ШаблоныСообщений",
    "Обсуждения",
    "Взаимодействия",
)

BSP_MECHANISM_MODULES = (
    "ДлительныеОперации",
    "ДлительныеОперацииКлиент",
    "ФоновыеЗадания",
    "ФоновыеЗаданияКлиент",
)


def classify_bsp_module(module_name: str) -> str | None:
    """Heuristic BSP role classification for 3.1.11 conventions."""
    name = module_name
    if name.endswith("Переопределяемый"):
        return "hook"
    if (
        name.endswith("Служебный")
        or name.endswith("СлужебныйКлиент")
        or name.endswith("СлужебныйСервер")
        or name.endswith("ПовтИсп")
        or name.endswith("Внутренний")
    ):
        return "internal"
    for prefix in BSP_PUBLIC_PREFIXES:
        if name == prefix or name.startswith(prefix):
            return "public_api"
    return None


def _split_method_ref(raw: str) -> tuple[str, str, str] | None:
    """Parse 'CommonModule.Module.Method' into ('CommonModule','Module','Method')."""
    if not raw:
        return None
    parts = raw.strip().split(".")
    if len(parts) < 3:
        return None
    return parts[0], parts[1], ".".join(parts[2:])


def _normalize_route_focus(root: str, focus: str | None) -> tuple[str | None, str | None]:
    """If focus looks like an HTTP route, map it to HTTPService.<Name>."""
    if not focus:
        return focus, None
    text = focus.strip()
    upper = text.upper()
    looks_route = "/" in text or upper.startswith(("GET ", "POST ", "PUT ", "DELETE ", "PATCH "))
    if not looks_route:
        return focus, None
    descriptors = _discover_descriptor_files(root).get("HTTPService", [])
    for abs_path, rel in descriptors:
        try:
            obj = _parse_metadata_object(abs_path, rel, "HTTPService", root, None)
        except Exception:
            continue
        service = obj["name"]
        for ut in obj.get("urlTemplates", []):
            for method in ut.get("methods", []):
                http_method = method.get("httpMethod", "")
                path = _join_route(obj.get("rootUrl", ""), ut.get("template", ""))
                full = f"{http_method} {path}".strip()
                if text.upper() == full.upper() or (text.upper() == http_method and False):
                    return f"HTTPService.{service}", f"HTTPService.{service}"
                if text.upper() in (full.upper(), path.upper()):
                    return f"HTTPService.{service}", f"HTTPService.{service}"
    return focus, None


def _join_route(root_url: str, template: str) -> str:
    root_part = (root_url or "").strip().strip("/")
    tpl = (template or "").strip()
    if not root_part:
        return "/" + tpl.lstrip("/") if not tpl.startswith("/") else tpl
    tpl_part = tpl.lstrip("/")
    return "/" + root_part + ("/" + tpl_part if tpl_part else "")


class Tracer:
    def __init__(self, root: str, graph: dict, *, depth: int = 2, scoped: bool = False,
                 bsp_version: str = REFERENCE_BSP_VERSION, reference_bsp_version: str = REFERENCE_BSP_VERSION,
                 cache_dir: str | None = None):
        self.root = os.path.abspath(root)
        self.graph = graph
        self.depth = depth
        self.scoped = scoped
        self.bsp_version = bsp_version
        self.reference_bsp_version = reference_bsp_version
        self.cache = None
        if cache_dir:
            ensure_cache_outside_root(cache_dir, self.root)
            self.cache = AnalysisCache(cache_dir)

        self.objects: dict[str, dict] = {o["id"]: o for o in graph["objects"]}
        self.modules: dict[str, dict] = {m["id"]: m for m in graph["modules"]}
        self.procedures: dict[str, dict] = {p["id"]: p for p in graph["procedures"]}
        self.edges: dict[str, dict] = {e["id"]: e for e in graph["edges"]}
        self.omissions: list[dict] = list(graph["omissions"])
        self._om_keys: set[str] = {json.dumps(o, ensure_ascii=False, sort_keys=True) for o in self.omissions}

        self.module_lookup: dict[tuple[str | None, str], dict] = {}
        self.common_modules: dict[str, dict] = {}
        self.proc_lookup: dict[tuple[str, str], str] = {}
        self.analyzed: dict[str, int] = {}
        self.analysis_data: dict[str, dict] = {}
        self.registers: dict[str, dict] = {}
        self.bsp_mismatch_reported = False
        self._build_lookups()

    # ---------- lookups / helpers ----------
    def _build_lookups(self) -> None:
        for mod in self.modules.values():
            key = ((mod.get("extension")), (mod.get("qualifiedName") or "").casefold())
            self.module_lookup[key] = mod
            if mod.get("kind") == "CommonModule" and not mod.get("extension"):
                self.common_modules[mod["name"].casefold()] = mod
        for proc in self.procedures.values():
            key = ((proc.get("extension")), (proc.get("qualifiedModule") or "").casefold(), proc["name"].casefold())
            self.proc_lookup[key] = proc["id"]
        for obj in self.objects.values():
            if obj.get("kind") in REGISTER_KINDS:
                self.registers.setdefault(obj["name"].casefold(), obj)

    def add_omission(self, om: dict) -> None:
        key = json.dumps(om, ensure_ascii=False, sort_keys=True)
        if key not in self._om_keys:
            self._om_keys.add(key)
            self.omissions.append(om)

    def add_edge(self, frm: str, to: str, kind: str, confidence: str, evs: list[dict],
                 note: str | None = None, extra: dict | None = None, tag: str | None = None) -> str:
        edge_id = f"edge:{kind}:{frm}->{to}"
        if tag:
            edge_id += f":{tag}"
        if edge_id in self.edges:
            existing = self.edges[edge_id]
            for ev in evs:
                if ev not in existing["evidence"]:
                    existing["evidence"].append(ev)
            existing["evidence"] = sorted_evidence(existing["evidence"])
            if note and not existing.get("note"):
                existing["note"] = note
            if extra:
                existing.update(extra)
            return edge_id
        edge = {
            "id": edge_id,
            "from": frm,
            "to": to,
            "kind": kind,
            "confidence": confidence,
            "evidence": sorted_evidence(evs),
        }
        if note:
            edge["note"] = note
        if extra:
            edge.update(extra)
        self.edges[edge_id] = edge
        return edge_id

    def ensure_placeholder(self, node_id: str, kind: str, name: str, extra: dict | None = None) -> str:
        if node_id not in self.objects and node_id not in self.procedures and node_id not in self.modules:
            node = {"id": node_id, "kind": kind, "name": name, "qualifiedName": name, "evidence": []}
            if extra:
                node.update(extra)
            self.objects[node_id] = node
        return node_id

    def ensure_metadata_object(self, kind: str, name: str) -> dict:
        oid = object_id(kind, name, None)
        if oid in self.objects:
            return self.objects[oid]
        rel = f"{KIND_TO_DIR.get(kind, kind + 's')}/{name}.xml"
        abs_path = os.path.join(self.root, rel)
        if os.path.isfile(abs_path):
            try:
                obj = _parse_metadata_object(abs_path, rel, kind, self.root, None)
                self.objects[obj["id"]] = obj
                if kind in REGISTER_KINDS:
                    self.registers.setdefault(name.casefold(), obj)
                return obj
            except Exception as exc:
                self.add_omission(
                    {
                        "kind": "metadataReadError",
                        "reason": f"Не удалось прочитать описание объекта {kind}.{name}: {exc}",
                        "path": rel,
                    }
                )
        node = {
            "id": oid,
            "kind": kind,
            "name": name,
            "qualifiedName": f"{kind}.{name}",
            "synonym": "",
            "evidence": [],
            "synthetic": True,
        }
        self.objects[oid] = node
        if kind in REGISTER_KINDS:
            self.registers.setdefault(name.casefold(), node)
        return node

    def find_module(self, qualified: str, extension: str | None = None) -> dict | None:
        mod = self.module_lookup.get((extension, qualified.casefold()))
        if mod:
            return mod
        # try to build module entry from a known path for handlers/services
        path = self._module_path_for_qualified(qualified, extension)
        if path:
            rel = os.path.relpath(path, self.root).replace(os.sep, "/")
            parts = qualified.split(".")
            mod = {
                "id": module_id(qualified, extension),
                "kind": "Module",
                "name": parts[-1],
                "qualifiedName": qualified,
                "owner": self._owner_for_qualified(qualified, extension),
                "file": rel,
                "extension": extension,
                "procedures": [],
                "evidence": [evidence(rel)],
            }
            self.modules[mod["id"]] = mod
            self.module_lookup[(extension, qualified.casefold())] = mod
            return mod
        return None

    def _module_path_for_qualified(self, qualified: str, extension: str | None) -> str | None:
        base = self.root
        ext_root = base
        if extension:
            ext_root = os.path.join(base, "Extensions")
            # extension directory name may differ from extension display name; try direct match
            candidates = []
            if os.path.isdir(ext_root):
                for d in sorted(os.listdir(ext_root)):
                    candidates.append(os.path.join(ext_root, d))
            found_root = None
            for d in candidates:
                cfgp = os.path.join(d, "Configuration.xml")
                if os.path.isfile(cfgp):
                    try:
                        from .indexer import _parse_configuration_file
                        c = _parse_configuration_file(cfgp, "Configuration.xml")
                        if c["name"] == extension or os.path.basename(d) == extension:
                            found_root = d
                            break
                    except Exception:
                        continue
            if found_root is None:
                return None
            ext_root = found_root
        parts = qualified.split(".")
        if parts[0] == "CommonModule" and len(parts) == 2:
            p = os.path.join(ext_root, "CommonModules", parts[1], "Ext", "Module.bsl")
            return p if os.path.isfile(p) else None
        if parts[0] == "HTTPService" and len(parts) >= 2:
            p = os.path.join(ext_root, "HTTPServices", parts[1], "Ext", "Module.bsl")
            return p if os.path.isfile(p) else None
        if parts[0] == "WebService" and len(parts) == 2:
            p = os.path.join(ext_root, "WebServices", parts[1], "Ext", "Module.bsl")
            return p if os.path.isfile(p) else None
        if len(parts) >= 3 and parts[0] in KIND_TO_DIR:
            dirname = KIND_TO_DIR[parts[0]]
            p = os.path.join(ext_root, dirname, parts[1], "Ext", parts[2] + ".bsl")
            return p if os.path.isfile(p) else None
        return None

    def _owner_for_qualified(self, qualified: str, extension: str | None) -> str | None:
        parts = qualified.split(".")
        if len(parts) >= 2 and parts[0] in KIND_TO_DIR:
            return object_id(parts[0], parts[1], extension)
        return None

    def ensure_analyzed(self, mod: dict, level: int) -> dict:
        mid = mod["id"]
        if mid in self.analysis_data:
            return self.analysis_data[mid]
        rel = mod["file"]
        path = os.path.join(self.root, rel)
        texts = read_text(path)
        text = texts[0] if isinstance(texts, tuple) else texts
        analysis = bsl.analyze_bsl(text, mod["qualifiedName"])
        self.analysis_data[mid] = analysis
        self.analyzed[mid] = level
        mod["lineCount"] = analysis["lineCount"]
        mod["analyzed"] = True
        names = []
        for proc in analysis["procedures"]:
            names.append(proc["name"])
            pid = procedure_id(mod["qualifiedName"], proc["name"], mod.get("extension"))
            key = (mod.get("extension"), mod["qualifiedName"].casefold(), proc["name"].casefold())
            if pid not in self.procedures:
                node = {
                    "id": pid,
                    "module": mid,
                    "qualifiedModule": mod["qualifiedName"],
                    "name": proc["name"],
                    "kind": proc["kind"],
                    "lineStart": proc["lineStart"],
                    "lineEnd": proc["lineEnd"],
                    "evidence": [
                        evidence(
                            rel,
                            lines=(proc["lineStart"], proc["lineEnd"]),
                            snippet=make_snippet(
                                analysis["lines"],
                                proc["lineStart"],
                                min(proc["lineEnd"], proc["lineStart"] + 3),
                            ),
                        )
                    ],
                }
                if mod.get("extension"):
                    node["extension"] = mod["extension"]
                self.procedures[pid] = node
            self.proc_lookup[key] = pid
        mod["procedures"] = names
        return analysis

    def proc_node_id(self, mod: dict, proc_name: str | None) -> str:
        if proc_name:
            pid = self.proc_lookup.get(
                (mod.get("extension"), mod["qualifiedName"].casefold(), proc_name.casefold())
            )
            if pid:
                return pid
        return mod["id"]

    def proc_evidence(self, mod: dict, proc_name: str | None) -> list[dict]:
        pid = self.proc_node_id(mod, proc_name)
        node = self.procedures.get(pid)
        if node:
            return [dict(e) for e in node.get("evidence", [])]
        return [evidence(mod["file"])]

    def _need_module(self, mod: dict | None, level: int) -> dict | None:
        """Ensure module analyzed within depth; returns analysis or None if beyond depth."""
        if mod is None:
            return None
        if mod["id"] in self.analysis_data:
            return self.analysis_data[mod["id"]]
        if self.scoped and level > self.depth:
            return None
        return self.ensure_analyzed(mod, level)

    # ---------- tracing phases ----------
    def trace(self, focus: str | None) -> dict:
        # 1) metadata-driven relations on objects already in graph
        metadata_modules: list[dict] = []
        for obj in list(self.objects.values()):
            kind = obj.get("kind")
            if kind == "Document":
                for rec in obj.get("registerRecords") or []:
                    target = self.ensure_metadata_object(rec["kind"], rec["name"])
                    self.add_edge(
                        obj["id"],
                        target["id"],
                        "writes",
                        "confirmed",
                        [evidence(obj["evidence"][0]["file"], xml_path=rec.get("xmlPath", "/MetaDataObject/Document/Properties/RegisterRecords"))],
                        note="Неявная связь: движения регистра объявлены в метаданных документа (RegisterRecords)",
                        extra={"implicit": True, "direction": "write", "mechanism": "RegisterRecords"},
                        tag="metadata",
                    )
            elif kind == "EventSubscription":
                self._trace_subscription(obj, metadata_modules)
            elif kind == "HTTPService":
                self._trace_http_service(obj, metadata_modules)
            elif kind == "ScheduledJob":
                self._trace_job(obj, metadata_modules)
            elif kind == "ExchangePlan":
                self._trace_exchange_plan(obj, metadata_modules)

        # 2) seed modules and BFS over calls
        seeds: list[tuple[dict, int]] = []
        for mod in metadata_modules:
            seeds.append((mod, 0))
        if focus:
            # modules owned by focused metadata objects (including handlers already queued)
            focused_ids = self._focused_object_ids(focus)
            for mod in self.modules.values():
                if mod.get("owner") in focused_ids:
                    seeds.append((mod, 0))
            # extension modules for the same owner if focus object has extension
            if not focused_ids:
                pass
        else:
            for mod in self.modules.values():
                seeds.append((mod, 0))
        # For focus on exchange plan, plan modules already queued in _trace_exchange_plan
        queue: deque[tuple[dict, int]] = deque()
        seen_seed: set[str] = set()
        for mod, level in seeds:
            if mod["id"] not in seen_seed:
                seen_seed.add(mod["id"])
                queue.append((mod, level))
        if focus:
            # also analyze extensions matching focus owner
            focused_ids = self._focused_object_ids(focus)
            for mod in self.modules.values():
                if mod.get("extension") and mod.get("owner") in focused_ids and mod["id"] not in seen_seed:
                    seen_seed.add(mod["id"])
                    queue.append((mod, 0))

        while queue:
            mod, level = queue.popleft()
            if mod["id"] in self._processed:
                continue
            if self.scoped and level > self.depth:
                continue
            analysis = self.analysis_data.get(mod["id"]) or self.ensure_analyzed(mod, level)
            # calls
            for call in analysis["calls"]:
                modname = call["module"]
                target_module = self.common_modules.get(modname.casefold())
                if target_module is None:
                    # maybe extension common module or not in walked list
                    target_module = self.find_module(f"CommonModule.{modname}", None)
                if target_module is None:
                    continue
                target_qualified = target_module["qualifiedName"]
                target_proc = call["method"]
                target_proc_id = procedure_id(target_qualified, target_proc, target_module.get("extension"))
                next_level = level + 1
                owner_id = self.proc_node_id(mod, call.get("owner"))
                # look up procedure existence; analyze target if needed
                target_analysis = self._need_module(target_module, next_level)
                exists = bool(
                    target_analysis is not None
                    and any(p["name"].casefold() == target_proc.casefold() for p in target_analysis["procedures"])
                )
                # if same module, analysis already exists
                if target_analysis is None:
                    if self.scoped and next_level > self.depth:
                        self.add_omission(
                            {
                                "kind": "scopeLimit",
                                "reason": f"Вызов {modname}.{target_proc} вне глубины анализа {self.depth}; модуль не читался",
                                "path": mod["file"],
                                "line": call["line"],
                                "detail": f"{mod['qualifiedName']}.{call.get('owner') or '<module>'} -> CommonModule.{modname}.{target_proc}",
                            }
                        )
                    continue
                if exists:
                    # refresh proc id (case-insensitive)
                    pid = None
                    for p in target_analysis["procedures"]:
                        if p["name"].casefold() == target_proc.casefold():
                            pid = procedure_id(target_qualified, p["name"], target_module.get("extension"))
                            break
                    pid = pid or target_proc_id
                    if pid not in self.procedures and target_module["id"] in self.analysis_data:
                        pass
                    role = classify_bsp_module(modname)
                    kind = "calls"
                    extra = {}
                    note = None
                    if role:
                        verified = self.bsp_version == self.reference_bsp_version
                        extra["bsp"] = {
                            "version": self.reference_bsp_version,
                            "projectVersion": self.bsp_version,
                            "role": role,
                            "verified": verified,
                        }
                        if modname in BSP_MECHANISM_MODULES:
                            kind = "bspMechanism"
                            note = "Вызов механизма фоновых заданий/длительных операций БСП"
                        else:
                            note = f"Вызов метода БСП ({role})"
                        if not verified and not self.bsp_mismatch_reported:
                            self.bsp_mismatch_reported = True
                            self.add_omission(
                                {
                                    "kind": "bspVersionMismatch",
                                    "reason": (
                                        f"Версия БСП проекта {self.bsp_version} отличается от справочника "
                                        f"{self.reference_bsp_version}; сигнатуры БСП не подтверждены как проверенные"
                                    ),
                                    "source": "bsp-conventions.md",
                                    "detail": f"project={self.bsp_version}; reference={self.reference_bsp_version}",
                                }
                            )
                    self.add_edge(
                        owner_id,
                        pid,
                        kind,
                        "confirmed",
                        [evidence(mod["file"], lines=(call["line"], call["line"]), snippet=call.get("snippet")),
                         *self.proc_evidence(target_module, target_proc)],
                        note=note,
                        extra=extra,
                        tag=f"L{call['line']}" if extra else None,
                    )
                    # schedule newly analyzed target for its own outgoing calls
                    if target_module["id"] not in [m["id"] for m, _ in queue] and target_module["id"] not in self._processed:
                        queue.append((target_module, next_level))
                else:
                    ph = self.ensure_placeholder(
                        f"unresolved:{mod['file']}:L{call['line']}:{modname}.{target_proc}",
                        "unresolved",
                        f"{modname}.{target_proc}",
                        {"module": modname, "method": target_proc},
                    )
                    eid = self.add_edge(
                        owner_id,
                        ph,
                        "calls",
                        "unresolved",
                        [evidence(mod["file"], lines=(call["line"], call["line"]), snippet=call.get("snippet"))],
                        note="Процедура не найдена в проанализированном модуле",
                        tag=f"L{call['line']}",
                    )
                    self.add_omission(
                        {
                            "kind": "unresolvedCall",
                            "reason": f"Вызов {modname}.{target_proc} не разрешён: процедура не найдена",
                            "edgeId": eid,
                            "path": mod["file"],
                            "line": call["line"],
                        }
                    )
            # register writes / reads / dynamic / annotations
            self._trace_bsl_usages(mod, analysis)
            self._processed.add(mod["id"])

        # 3) finalized sorted graph
        self.objects = dict(sorted(self.objects.items()))
        self.modules = dict(sorted(self.modules.items()))
        self.procedures = dict(sorted(self.procedures.items()))
        edges = sorted(self.edges.values(), key=lambda e: e["id"])
        omissions = sorted(
            self.omissions,
            key=lambda o: (
                str(o.get("kind", "")),
                str(o.get("path", o.get("source", ""))),
                str(o.get("edgeId", "")),
                str(o.get("detail", "")),
                str(o.get("reason", "")),
            ),
        )
        graph = dict(self.graph)
        graph["objects"] = list(self.objects.values())
        graph["modules"] = list(self.modules.values())
        graph["procedures"] = list(self.procedures.values())
        graph["edges"] = edges
        graph["omissions"] = omissions
        graph["configuration"] = dict(graph["configuration"])
        graph["configuration"]["stats"] = dict(graph["configuration"].get("stats", {}))
        graph["configuration"]["stats"]["afterTrace"] = {
            "objects": len(graph["objects"]),
            "modules": len(graph["modules"]),
            "procedures": len(graph["procedures"]),
            "edges": len(edges),
            "confirmed": sum(1 for e in edges if e["confidence"] == "confirmed"),
            "inferred": sum(1 for e in edges if e["confidence"] == "inferred"),
            "unresolved": sum(1 for e in edges if e["confidence"] == "unresolved"),
            "omissions": len(omissions),
        }
        graph["configuration"]["bspVersion"] = self.reference_bsp_version
        graph["configuration"]["projectBspVersion"] = self.bsp_version
        return graph

    _processed: set[str]

    def _focused_object_ids(self, focus: str) -> set[str]:
        """Objects in graph that are seed focus objects (top-level metadata)."""
        f = focus.strip().casefold()
        f = f.removeprefix("object:").casefold()
        ids = set()
        for obj in self.objects.values():
            if obj.get("kind") in (
                "httpRoute", "unresolved", "dynamicCall", "webServiceOperation", "procedure"
            ):
                continue
            q = (obj.get("qualifiedName") or "").casefold()
            n = (obj.get("name") or "").casefold()
            if q == f or n == f or q.endswith("." + f) or obj["id"].casefold() == object_id("x", "x"):
                ids.add(obj["id"])
        if not ids:
            # if focus is short name matching part of qualified name
            for obj in self.objects.values():
                if obj.get("kind") in ("httpservice", "webService"):
                    pass
                q = (obj.get("qualifiedName") or "").casefold()
                if f and (q == f or q.endswith("." + f) or (obj.get("name") or "").casefold() == f):
                    ids.add(obj["id"])
        return ids

    # ---------- metadata handlers ----------
    def _trace_subscription(self, obj: dict, queue: list[dict]) -> None:
        rel = obj["evidence"][0]["file"]
        # DefinedType sources
        resolved_types: list[str] = []
        for ref in obj.get("sourceRefs") or []:
            if ref["kind"] == "DefinedType":
                dt = self.ensure_metadata_object("DefinedType", ref["name"])
                self.add_edge(
                    obj["id"],
                    dt["id"],
                    "usesDefinedType",
                    "confirmed",
                    [evidence(rel, xml_path="/MetaDataObject/EventSubscription/Properties/Source")],
                    note=f"Источник события задан через определяемый тип {ref['raw']}",
                    tag="source",
                )
                for tref in dt.get("typeRefs") or []:
                    resolved_types.append(tref["raw"])
        if resolved_types:
            obj["sourceObjectTypes"] = sorted(set(resolved_types))
        raw_handler = obj.get("handler") or ""
        parsed = _split_method_ref(raw_handler)
        if not parsed:
            ph = self.ensure_placeholder(
                f"unresolved:{obj['id']}:handler", "unresolved", raw_handler or "<handler>"
            )
            eid = self.add_edge(
                obj["id"], ph, "subscribes", "unresolved",
                [evidence(rel, xml_path="/MetaDataObject/EventSubscription/Properties/Handler")],
                note="Обработчик подписки не указан или имеет неожиданный формат",
            )
            self.add_omission(
                {
                    "kind": "handlerNotFound",
                    "reason": f"Не удалось разобрать обработчик подписки {raw_handler!r}",
                    "edgeId": eid,
                    "path": rel,
                }
            )
            return
        _, mod_name, method = parsed
        mod = self.find_module(f"CommonModule.{mod_name}", None)
        if mod is None:
            ph = self.ensure_placeholder(
                f"unresolved:{obj['id']}:handler", "unresolved", raw_handler
            )
            eid = self.add_edge(
                obj["id"], ph, "subscribes", "unresolved",
                [evidence(rel, xml_path="/MetaDataObject/EventSubscription/Properties/Handler")],
                note=f"Модуль обработчика CommonModule.{mod_name} не найден",
            )
            self.add_omission(
                {
                    "kind": "handlerNotFound",
                    "reason": f"Модуль обработчика подписки CommonModule.{mod_name} не найден",
                    "edgeId": eid,
                    "path": rel,
                }
            )
            return
        analysis = self.ensure_analyzed(mod, 0)
        proc_match = next((p for p in analysis["procedures"] if p["name"].casefold() == method.casefold()), None)
        if proc_match:
            pid = procedure_id(mod["qualifiedName"], proc_match["name"], mod.get("extension"))
            self.add_edge(
                obj["id"], pid, "subscribes", "confirmed",
                [evidence(rel, xml_path="/MetaDataObject/EventSubscription/Properties/Handler"),
                 evidence(rel, xml_path="/MetaDataObject/EventSubscription/Properties/Event"),
                 *self.proc_evidence(mod, proc_match["name"])],
                note=f"Событие {obj.get('event') or ''}; обработчик {mod_name}.{proc_match['name']}",
            )
            queue.append(mod)
        else:
            ph = self.ensure_placeholder(f"unresolved:{obj['id']}:handler", "unresolved", raw_handler)
            eid = self.add_edge(
                obj["id"], ph, "subscribes", "unresolved",
                [evidence(rel, xml_path="/MetaDataObject/EventSubscription/Properties/Handler")],
                note=f"Процедура {method} не найдена в модуле CommonModule.{mod_name}",
            )
            self.add_omission(
                {
                    "kind": "handlerNotFound",
                    "reason": f"Процедура обработчика подписки {raw_handler} не найдена",
                    "edgeId": eid,
                    "path": rel,
                }
            )
            queue.append(mod)

    def _trace_http_service(self, obj: dict, queue: list[dict]) -> None:
        rel = obj["evidence"][0]["file"]
        service = obj["name"]
        mod = self.find_module(f"HTTPService.{service}.Module", None)
        analysis = None
        if mod is not None:
            analysis = self.ensure_analyzed(mod, 0)
            queue.append(mod)
        root_url = obj.get("rootUrl") or ""
        for ut in obj.get("urlTemplates") or []:
            template = ut.get("template") or ""
            path = _join_route(root_url, template)
            for m in ut.get("methods") or []:
                method_name = m.get("name") or ""
                http_method = m.get("httpMethod") or ""
                handler = m.get("handler") or ""
                route_id = f"route:{service}.{ut.get('name') or ''}.{method_name}"
                route_name = f"{http_method} {path}".strip()
                route_node = {
                    "id": route_id,
                    "kind": "httpRoute",
                    "name": route_name,
                    "qualifiedName": f"HTTPService.{service}.{http_method} {path}",
                    "service": service,
                    "httpMethod": http_method,
                    "path": path,
                    "urlTemplate": template,
                    "templateName": ut.get("name"),
                    "handler": handler,
                    "evidence": [evidence(rel, xml_path=m.get("xmlPath") or "/MetaDataObject/HTTPService")],
                }
                self.objects[route_id] = route_node
                xml_ev = evidence(rel, xml_path=m.get("xmlPath") or "/MetaDataObject/HTTPService")
                proc_match = None
                if analysis is not None and handler:
                    proc_match = next(
                        (p for p in analysis["procedures"] if p["name"].casefold() == handler.casefold()),
                        None,
                    )
                if proc_match and mod is not None:
                    pid = procedure_id(mod["qualifiedName"], proc_match["name"], mod.get("extension"))
                    self.add_edge(
                        route_id, pid, "handlesRoute", "confirmed",
                        [xml_ev, *self.proc_evidence(mod, proc_match["name"])],
                        note=f"HTTP-сервис {service}: {http_method} {path} -> {handler}",
                    )
                else:
                    reason = (
                        f"Обработчик {handler} не найден в модуле HTTP-сервиса {service}"
                        if mod is not None
                        else f"Модуль HTTP-сервиса HTTPService.{service} не найден"
                    )
                    ph = self.ensure_placeholder(f"unresolved:{route_id}:handler", "unresolved", handler or route_name)
                    eid = self.add_edge(
                        route_id, ph, "handlesRoute", "unresolved", [xml_ev], note=reason,
                    )
                    self.add_omission(
                        {
                            "kind": "routeHandlerNotFound",
                            "reason": reason,
                            "edgeId": eid,
                            "path": rel,
                            "detail": f"{http_method} {path}",
                        }
                    )

    def _trace_job(self, obj: dict, queue: list[dict]) -> None:
        rel = obj["evidence"][0]["file"]
        raw_method = obj.get("methodName") or ""
        parsed = _split_method_ref(raw_method)
        evs = [evidence(rel, xml_path="/MetaDataObject/ScheduledJob/Properties/MethodName")]
        if obj.get("scheduleFile"):
            evs.append(evidence(obj["scheduleFile"], xml_path="/Schedule", note="расписание задания"))
        if not parsed:
            ph = self.ensure_placeholder(f"unresolved:{obj['id']}:handler", "unresolved", raw_method or "<method>")
            eid = self.add_edge(obj["id"], ph, "runsOnSchedule", "unresolved", evs,
                                note="Метод регламентного задания не указан или не разобран")
            self.add_omission(
                {
                    "kind": "handlerNotFound",
                    "reason": f"Не удалось разобрать MethodName регламентного задания {raw_method!r}",
                    "edgeId": eid,
                    "path": rel,
                }
            )
            return
        _, mod_name, method = parsed
        mod = self.find_module(f"CommonModule.{mod_name}", None)
        if mod is None:
            ph = self.ensure_placeholder(f"unresolved:{obj['id']}:handler", "unresolved", raw_method)
            eid = self.add_edge(obj["id"], ph, "runsOnSchedule", "unresolved", evs,
                                note=f"Модуль обработчика CommonModule.{mod_name} не найден")
            self.add_omission(
                {
                    "kind": "handlerNotFound",
                    "reason": f"Модуль обработчика задания CommonModule.{mod_name} не найден",
                    "edgeId": eid,
                    "path": rel,
                }
            )
            return
        analysis = self.ensure_analyzed(mod, 0)
        proc_match = next((p for p in analysis["procedures"] if p["name"].casefold() == method.casefold()), None)
        if proc_match:
            pid = procedure_id(mod["qualifiedName"], proc_match["name"], mod.get("extension"))
            self.add_edge(
                obj["id"], pid, "runsOnSchedule", "confirmed",
                [*evs, *self.proc_evidence(mod, proc_match["name"])],
                note=f"Регламентное задание вызывает {mod_name}.{proc_match['name']}; Use={obj.get('use')}",
            )
        else:
            ph = self.ensure_placeholder(f"unresolved:{obj['id']}:handler", "unresolved", raw_method)
            eid = self.add_edge(obj["id"], ph, "runsOnSchedule", "unresolved", evs,
                                note=f"Процедура {method} не найдена в CommonModule.{mod_name}")
            self.add_omission(
                {
                    "kind": "handlerNotFound",
                    "reason": f"Процедура обработчика задания {raw_method} не найдена",
                    "edgeId": eid,
                    "path": rel,
                }
            )
        queue.append(mod)

    def _trace_exchange_plan(self, obj: dict, queue: list[dict]) -> None:
        content_file = obj.get("contentFile")
        for item in obj.get("content") or []:
            target = self.ensure_metadata_object(item["kind"], item["name"])
            self.add_edge(
                obj["id"], target["id"], "exchangeContent", "confirmed",
                [evidence(content_file or obj["evidence"][0]["file"],
                          xml_path=item.get("xmlPath") or "/ExchangePlanContent")],
                note=f"Состав плана обмена {obj['name']}; AutoRecord={item.get('autoRecord') or ''}",
                tag=f"{item['kind']}.{item['name']}",
            )
        if obj.get("hasObjectModule") or obj.get("hasManagerModule"):
            for suffix in ("ObjectModule", "ManagerModule"):
                if not obj.get("has" + ("ObjectModule" if suffix == "ObjectModule" else "ManagerModule")):
                    continue
                mod = self.find_module(f"ExchangePlan.{obj['name']}.{suffix}", obj.get("extension"))
                if mod is None:
                    continue
                analysis = self.ensure_analyzed(mod, 0)
                queue.append(mod)
                for proc in analysis["procedures"]:
                    pid = procedure_id(mod["qualifiedName"], proc["name"], mod.get("extension"))
                    self.add_edge(
                        obj["id"], pid, "hasProcedure", "confirmed",
                        self.proc_evidence(mod, proc["name"]),
                        note=f"Процедура модуля плана обмена {suffix}",
                        tag=f"{suffix}.{proc['name']}",
                    )

    # ---------- BSL usages ----------
    def _resolve_register(self, kind_hint: str | None, name: str) -> dict:
        reg = self.registers.get(name.casefold())
        if reg is not None:
            return reg
        if kind_hint:
            return self.ensure_metadata_object(kind_hint, name)
        for rkind in REGISTER_KINDS:
            rel = f"{KIND_TO_DIR[rkind]}/{name}.xml"
            if os.path.isfile(os.path.join(self.root, rel)):
                return self.ensure_metadata_object(rkind, name)
        return self.ensure_metadata_object("InformationRegister", name)

    def _trace_bsl_usages(self, mod: dict, analysis: dict) -> None:
        mod_ext = mod.get("extension")
        for item in analysis["registerWrites"]:
            reg = self._resolve_register(item.get("registerKind"), item["register"])
            owner = self.proc_node_id(mod, item.get("owner"))
            self.add_edge(
                owner, reg["id"], "writes", "confirmed",
                [evidence(mod["file"], lines=(item["line"], item["line"]), snippet=item.get("snippet"))],
                note=f"Запись регистра: {item.get('mechanism')}",
                extra={"direction": "write", "mechanism": item.get("mechanism")},
                tag=f"L{item['line']}:{item.get('mechanism')}",
            )
        for item in analysis["registerReads"]:
            reg = self._resolve_register(item.get("registerKind"), item["register"])
            owner = self.proc_node_id(mod, item.get("owner"))
            self.add_edge(
                owner, reg["id"], "reads", "confirmed",
                [evidence(mod["file"], lines=(item["line"], item["line"]), snippet=item.get("snippet"))],
                note=("Чтение регистра запросом" if item.get("mechanism") == "query"
                      else f"Чтение регистра: {item.get('mechanism')}"),
                extra={"direction": "read", "mechanism": item.get("mechanism")},
                tag=f"L{item['line']}:{item.get('mechanism')}",
            )
        for item in analysis["dynamicCalls"]:
            owner = self.proc_node_id(mod, item.get("owner"))
            target = self.ensure_placeholder(
                f"dynamic:{item['name']}", "dynamicCall", item["name"],
                {"mechanism": "dynamic"},
            )
            eid = self.add_edge(
                owner, target, "calls", "unresolved",
                [evidence(mod["file"], lines=(item["line"], item["line"]), snippet=item.get("snippet"))],
                note="Динамический вызов: цель определяется во время выполнения",
                tag=f"L{item['line']}:{item['name']}",
            )
            self.add_omission(
                {
                    "kind": "unresolvedDynamicCall",
                    "reason": f"Динамический вызов {item['name']} не разрешается статически",
                    "edgeId": eid,
                    "path": mod["file"],
                    "line": item["line"],
                }
            )
        if mod_ext:
            self._trace_interceptors(mod, analysis)

    def _trace_interceptors(self, mod: dict, analysis: dict) -> None:
        ext = mod.get("extension")
        for ann in analysis["annotations"]:
            proc_name = ann.get("procedure")
            owner_proc = None
            for p in analysis["procedures"]:
                if p["name"] == proc_name:
                    owner_proc = p
                    break
            owner_id = self.proc_node_id(mod, proc_name)
            orig_qualified = mod["qualifiedName"]
            target_method = ann.get("target") or ""
            orig_mod = None
            # main module with same qualified name
            for candidate in self.modules.values():
                if candidate.get("extension") is None and candidate["qualifiedName"].casefold() == orig_qualified.casefold():
                    orig_mod = candidate
                    break
            target_pid = None
            if orig_mod is not None:
                orig_analysis = self.ensure_analyzed(orig_mod, 0)
                target_proc = next(
                    (p for p in orig_analysis["procedures"] if p["name"].casefold() == target_method.casefold()),
                    None,
                )
                if target_proc:
                    target_pid = procedure_id(orig_qualified, target_proc["name"], None)
            evs = [
                evidence(
                    mod["file"],
                    lines=(ann["line"], ann["line"]),
                    snippet=ann.get("snippet"),
                    note=f"&{ann.get('rawKind')}(\"{target_method}\")",
                )
            ]
            if owner_proc:
                evs.append(
                    evidence(mod["file"], lines=(owner_proc["lineStart"], owner_proc["lineEnd"]),
                             snippet=make_snippet(analysis["lines"], owner_proc["lineStart"],
                                                  min(owner_proc["lineEnd"], owner_proc["lineStart"] + 2)))
                )
            if target_pid and target_pid in self.procedures:
                evs.extend(self.procedures[target_pid].get("evidence", []))
                self.add_edge(
                    owner_id, target_pid, "intercepts", "confirmed", evs,
                    note=f"Перехват расширением {ext}: тип {ann.get('kind')} метода {target_method}",
                    extra={"interceptionType": ann.get("kind"), "extension": ext},
                    tag=f"{ann.get('kind')}:{owner_id}",
                )
            else:
                ph = self.ensure_placeholder(
                    f"unresolved:intercept:{owner_id}:{target_method}", "unresolved",
                    f"{orig_qualified}.{target_method}",
                )
                eid = self.add_edge(
                    owner_id, ph, "intercepts", "unresolved", evs,
                    note=f"Исходный метод {orig_qualified}.{target_method} не найден",
                    extra={"interceptionType": ann.get("kind"), "extension": ext},
                    tag=f"{ann.get('kind')}:{owner_id}",
                )
                self.add_omission(
                    {
                        "kind": "interceptedMethodNotFound",
                        "reason": f"Исходный метод {orig_qualified}.{target_method} для перехватчика расширения не найден",
                        "edgeId": eid,
                        "path": mod["file"],
                        "line": ann["line"],
                    }
                )


def build_trace(
    root: str,
    *,
    focus: str | None = None,
    depth: int = 2,
    bsp_version: str = REFERENCE_BSP_VERSION,
    reference_bsp_version: str = REFERENCE_BSP_VERSION,
    cache_dir: str | None = None,
    include_extensions: bool = True,
) -> dict:
    """Trace explicit and implicit 1C links and return the evidence graph."""
    root_abs = os.path.abspath(root)
    original_focus = focus
    resolved_focus, _ = _normalize_route_focus(root_abs, focus)
    scoped = bool(resolved_focus)
    graph = index_configuration(
        root_abs,
        focus=resolved_focus if scoped else None,
        metadata_only=True,
        cache_dir=cache_dir,
        include_extensions=include_extensions,
        depth=depth,
    )
    graph["configuration"]["analysisScope"] = {
        "mode": "scoped" if scoped else "full",
        "focus": original_focus if scoped else None,
        "resolvedFocus": resolved_focus if scoped else None,
        "depth": depth if scoped else None,
        "readOnly": True,
    }
    tracer = Tracer(
        root_abs, graph, depth=depth, scoped=scoped,
        bsp_version=bsp_version, reference_bsp_version=reference_bsp_version,
        cache_dir=cache_dir,
    )
    tracer._processed = set()
    return tracer.trace(resolved_focus if scoped else None)
