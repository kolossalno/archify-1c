"""Indexer for 1C:Enterprise XML configuration dumps (designer format + CFE)."""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from collections import Counter

from .cache import AnalysisCache, ensure_cache_outside_root
from .files import decode_bytes, read_bytes
from .schema import SCHEMA_VERSION
from .util import evidence, local_name

MD_NS = "http://v8.1c.ru/8.3/MDClasses"
V8_NS = "http://v8.1c.ru/8.1/data/core"
XR_NS = "http://v8.1c.ru/8.3/xcf/readable"

DIR_TO_KIND = {
    "AccumulationRegisters": "AccumulationRegister",
    "AccountingRegisters": "AccountingRegister",
    "BusinessProcesses": "BusinessProcess",
    "CalculationRegisters": "CalculationRegister",
    "Catalogs": "Catalog",
    "ChartsOfAccounts": "ChartOfAccounts",
    "ChartsOfCalculationTypes": "ChartOfCalculationTypes",
    "ChartsOfCharacteristicTypes": "ChartOfCharacteristicTypes",
    "CommandGroups": "CommandGroup",
    "CommonAttributes": "CommonAttribute",
    "CommonCommands": "CommonCommand",
    "CommonForms": "CommonForm",
    "CommonModules": "CommonModule",
    "CommonPictures": "CommonPicture",
    "CommonTemplates": "CommonTemplate",
    "Constants": "Constant",
    "DataProcessors": "DataProcessor",
    "DefinedTypes": "DefinedType",
    "DocumentJournals": "DocumentJournal",
    "DocumentNumerators": "DocumentNumerator",
    "Documents": "Document",
    "Enums": "Enum",
    "EventSubscriptions": "EventSubscription",
    "ExchangePlans": "ExchangePlan",
    "FilterCriteria": "FilterCriterion",
    "FunctionalOptions": "FunctionalOption",
    "FunctionalOptionsParameters": "FunctionalOptionsParameter",
    "HTTPServices": "HTTPService",
    "InformationRegisters": "InformationRegister",
    "Languages": "Language",
    "Reports": "Report",
    "Roles": "Role",
    "ScheduledJobs": "ScheduledJob",
    "SessionParameters": "SessionParameter",
    "SettingsStorages": "SettingsStorage",
    "StyleItems": "StyleItem",
    "Subsystems": "Subsystem",
    "Tasks": "Task",
    "WSReferences": "WSReference",
    "WebServices": "WebService",
    "XDTOPackages": "XDTOPackage",
}

KIND_TO_DIR = {v: k for k, v in DIR_TO_KIND.items()}

REGISTER_KINDS = (
    "InformationRegister",
    "AccumulationRegister",
    "AccountingRegister",
    "CalculationRegister",
)

REF_PREFIX_TO_KIND = {
    "CatalogRef": "Catalog",
    "CatalogObject": "Catalog",
    "DocumentRef": "Document",
    "DocumentObject": "Document",
    "InformationRegisterRecord": "InformationRegister",
    "AccumulationRegisterRecord": "AccumulationRegister",
    "AccountingRegisterRecord": "AccountingRegister",
    "CalculationRegisterRecord": "CalculationRegister",
    "ExchangePlanRef": "ExchangePlan",
    "ExchangePlanObject": "ExchangePlan",
    "EnumRef": "Enum",
    "ChartOfCharacteristicTypesRef": "ChartOfCharacteristicTypes",
    "ChartOfCharacteristicTypesObject": "ChartOfCharacteristicTypes",
    "ChartOfAccountsRef": "ChartOfAccounts",
    "ChartOfAccountsObject": "ChartOfAccounts",
    "ChartOfCalculationTypesRef": "ChartOfCalculationTypes",
    "ChartOfCalculationTypesObject": "ChartOfCalculationTypes",
    "DefinedType": "DefinedType",
    "CommonModule": "CommonModule",
    "Constant": "Constant",
}


class XmlParseError(Exception):
    def __init__(self, path: str, rel: str, reason: str):
        super().__init__(f"Некорректный XML: {rel}: {reason}")
        self.path = path
        self.rel = rel
        self.reason = reason


def object_id(kind: str, name: str, extension: str | None = None) -> str:
    prefix = f"{extension}:" if extension else ""
    return f"object:{prefix}{kind}.{name}"


def module_id(qualified: str, extension: str | None = None) -> str:
    prefix = f"{extension}:" if extension else ""
    return f"module:{prefix}{qualified}"


def procedure_id(qualified_module: str, proc_name: str, extension: str | None = None) -> str:
    prefix = f"{extension}:" if extension else ""
    return f"procedure:{prefix}{qualified_module}.{proc_name}"


def parse_xml_bytes(raw: bytes, path: str, rel: str) -> ET.Element:
    try:
        return ET.fromstring(raw)
    except Exception as first_error:
        text, _ = decode_bytes(raw)
        # strip XML declaration because ElementTree rejects encoding decl on str
        stripped = text
        if stripped.startswith("<?xml"):
            end = stripped.find("?>")
            if end != -1:
                stripped = stripped[end + 2 :]
        stripped = stripped.lstrip("\ufeff")
        try:
            return ET.fromstring(stripped)
        except Exception:
            reason = str(first_error)
            raise XmlParseError(path, rel, reason) from first_error


def parse_xml_file(path: str, rel: str) -> ET.Element:
    return parse_xml_bytes(read_bytes(path), path, rel)


def _child(elem: ET.Element | None, local: str) -> ET.Element | None:
    if elem is None:
        return None
    for ch in elem:
        if local_name(ch.tag) == local:
            return ch
    return None


def _children(elem: ET.Element | None, local: str) -> list[ET.Element]:
    if elem is None:
        return []
    return [ch for ch in elem if local_name(ch.tag) == local]


def _text(elem: ET.Element | None, default: str = "") -> str:
    if elem is None or elem.text is None:
        return default
    return elem.text.strip()


def _synonym(props: ET.Element | None) -> str:
    syn = _child(props, "Synonym")
    if syn is None:
        return ""
    items = [ch for ch in syn.iter() if local_name(ch.tag) == "item"]
    ru = ""
    for item in items:
        lang = _text(_child(item, "lang"))
        content = _text(_child(item, "content"))
        if lang == "ru" and content:
            ru = content
            break
        if not ru and content:
            ru = content
    return ru


def parse_reference(raw: str) -> dict | None:
    """Parse references like cfg:DefinedType.X, Catalog.X, Document.X."""
    original = (raw or "").strip()
    raw = original
    if not raw or "." not in raw:
        return None
    if raw.startswith("cfg:"):
        raw = raw[4:]
    parts = raw.split(".", 1)
    prefix, name = parts[0].strip(), parts[1].strip()
    kind = REF_PREFIX_TO_KIND.get(prefix)
    if kind is None and prefix in DIR_TO_KIND.values():
        kind = prefix
    if kind is None:
        return None
    return {"kind": kind, "name": name, "raw": original}


def _parse_configuration_file(path: str, rel: str) -> dict:
    root = parse_xml_file(path, rel)
    body = None
    for ch in root:
        if local_name(ch.tag) in ("Configuration", "ConfigurationExtension"):
            body = ch
            break
    if body is None:
        # some dumps put fields directly under root
        body = root
    is_ext = local_name(body.tag) == "ConfigurationExtension"
    props = _child(body, "Properties")
    name = _text(_child(props, "Name")) or os.path.basename(os.path.dirname(path))
    synonym = _synonym(props)
    declared = Counter()
    child_objects = _child(body, "ChildObjects")
    if child_objects is not None:
        for ch in child_objects:
            declared[local_name(ch.tag)] += 1
    return {
        "name": name,
        "version": _text(_child(props, "Version")),
        "compatibilityMode": _text(_child(props, "CompatibilityMode")),
        "configurationExtensionCompatibilityMode": _text(
            _child(props, "ConfigurationExtensionCompatibilityMode")
        ),
        "configurationExtensionPurpose": _text(
            _child(props, "ConfigurationExtensionPurpose")
        ),
        "scriptVariant": _text(_child(props, "ScriptVariant")),
        "synonym": synonym,
        "isExtension": is_ext,
        "declaredCounts": dict(sorted(declared.items())),
        "declaredObjectTypes": len(declared),
        "declaredObjectCount": sum(declared.values()),
        "rel": rel,
    }


def _parse_schedule(root: ET.Element, rel: str) -> None:
    # schedule structure varies; evidence is the file itself with root xml path
    return None


def _parse_metadata_object(
    path: str,
    rel: str,
    kind_from_dir: str,
    root_dir: str,
    extension: str | None,
    cache: AnalysisCache | None = None,
    root_id: str = "main",
) -> dict:
    st = os.stat(path)
    cache_key = None
    if cache is not None:
        cache_key = cache.key(root_id, rel, st, extra=f"meta:{kind_from_dir}:{extension or ''}")
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

    root = parse_xml_file(path, rel)
    body = None
    for ch in root:
        local = local_name(ch.tag)
        if local not in ("Configuration", "ConfigurationExtension"):
            body = ch
            break
    if body is None:
        raise XmlParseError(path, rel, "MetaDataObject не содержит объекта метаданных")
    kind = local_name(body.tag) or kind_from_dir
    props = _child(body, "Properties")
    name = _text(_child(props, "Name")) or os.path.splitext(os.path.basename(path))[0]
    syn = _synonym(props)
    qualified = f"{kind}.{name}"
    if kind == "Subsystem":
        rel_parts_for_name = rel.replace("\\", "/").split("/")[:-1]
        sub_chain = []
        for i, part in enumerate(rel_parts_for_name):
            if part == "Subsystems" and i + 1 < len(rel_parts_for_name):
                sub_chain.append(rel_parts_for_name[i + 1])
        if sub_chain:
            qualified = "Subsystem." + ".".join(sub_chain + [name])
    obj: dict = {
        "id": f"object:{extension + ':' if extension else ''}{qualified}",
        "kind": kind,
        "name": name,
        "qualifiedName": qualified,
        "synonym": syn,
        "evidence": [evidence(rel, xml_path=f"/MetaDataObject/{kind}/Properties/Name")],
    }
    if extension:
        obj["extension"] = extension
    belonging = _text(_child(props, "ObjectBelonging"))
    if extension or belonging:
        adopted = belonging.lower() == "adopted"
        obj["adopted"] = adopted
        obj["objectBelonging"] = belonging or ("Adopted" if extension else "")
        if adopted or extension:
            obj["sourceObject"] = object_id(kind, name, None)

    # attributes / tabular sections / forms from ChildObjects
    attrs: list[str] = []
    tabular: list[str] = []
    child_objects = _child(body, "ChildObjects")
    if child_objects is not None:
        for ch in child_objects:
            lname = local_name(ch.tag)
            if lname in ("Attribute", "Dimension", "Resource"):
                cprops = _child(ch, "Properties")
                cname = _text(_child(cprops, "Name"))
                if cname:
                    attrs.append(cname)
            elif lname == "TabularSection":
                cprops = _child(ch, "Properties")
                cname = _text(_child(cprops, "Name"))
                if cname:
                    tabular.append(cname)
    if attrs:
        obj["attributes"] = attrs
    if tabular:
        obj["tabularSections"] = tabular
    # forms directory listing (file system read only)
    obj_dir = os.path.dirname(path)
    forms_dir = os.path.join(obj_dir, name, "Forms")
    if os.path.isdir(forms_dir):
        try:
            forms = sorted(
                f[:-4] for f in os.listdir(forms_dir) if f.lower().endswith(".xml")
            )
            if forms:
                obj["forms"] = forms
        except OSError:
            pass
    # CommonForms own forms are not stored in Forms subdir; name itself is form
    if kind == "CommonForm":
        obj["forms"] = [name]

    if kind == "DefinedType":
        type_elem = _child(props, "Type")
        refs: list[dict] = []
        raw_types: list[str] = []
        if type_elem is not None:
            for ch in type_elem:
                val = (ch.text or "").strip()
                if val:
                    raw_types.append(val)
                    ref = parse_reference(val)
                    if ref:
                        refs.append(ref)
        obj["types"] = raw_types
        obj["typeRefs"] = refs
        obj["evidence"].append(
            evidence(rel, xml_path=f"/MetaDataObject/DefinedType/Properties/Type")
        )

    elif kind == "EventSubscription":
        event = _text(_child(props, "Event"))
        handler = _text(_child(props, "Handler"))
        sources: list[str] = []
        source_elem = _child(props, "Source")
        if source_elem is not None:
            for ch in source_elem.iter():
                if ch is source_elem:
                    continue
                val = (ch.text or "").strip()
                if val and "." in val:
                    sources.append(val)
        source_refs = [r for r in (parse_reference(s) for s in sources) if r]
        obj["event"] = event
        obj["handler"] = handler
        obj["sources"] = sources
        obj["sourceRefs"] = source_refs
        obj["sourceObjectTypes"] = [r["raw"] for r in source_refs if r["kind"] != "DefinedType"]
        obj["evidence"].append(
            evidence(rel, xml_path="/MetaDataObject/EventSubscription/Properties/Handler")
        )
        obj["evidence"].append(
            evidence(rel, xml_path="/MetaDataObject/EventSubscription/Properties/Source")
        )

    elif kind == "HTTPService":
        root_url = _text(_child(props, "RootURL"))
        templates: list[dict] = []
        if child_objects is not None:
            for ut in _children(child_objects, "URLTemplate"):
                uprops = _child(ut, "Properties")
                tname = _text(_child(uprops, "Name"))
                template = _text(_child(uprops, "Template"))
                methods: list[dict] = []
                uchild = _child(ut, "ChildObjects")
                for m in _children(uchild, "Method"):
                    mprops = _child(m, "Properties")
                    methods.append(
                        {
                            "name": _text(_child(mprops, "Name")),
                            "httpMethod": _text(_child(mprops, "HTTPMethod")).upper(),
                            "handler": _text(_child(mprops, "Handler")),
                            "xmlPath": (
                                f"/MetaDataObject/HTTPService/ChildObjects/"
                                f"URLTemplate[Name='{tname}']/ChildObjects/Method[Name='{_text(_child(mprops, 'Name'))}']"
                            ),
                        }
                    )
                templates.append(
                    {
                        "name": tname,
                        "template": template,
                        "methods": methods,
                        "xmlPath": f"/MetaDataObject/HTTPService/ChildObjects/URLTemplate[Name='{tname}']/Properties/Template",
                    }
                )
        obj["rootUrl"] = root_url
        obj["urlTemplates"] = templates
        obj["evidence"].append(
            evidence(rel, xml_path="/MetaDataObject/HTTPService/Properties/RootURL")
        )

    elif kind == "WebService":
        operations: list[str] = []
        if child_objects is not None:
            for op in _children(child_objects, "Operation"):
                oprops = _child(op, "Properties")
                oname = _text(_child(oprops, "Name"))
                if oname:
                    operations.append(oname)
        obj["operations"] = operations
        obj["supportedTracing"] = False

    elif kind == "ScheduledJob":
        method_name = _text(_child(props, "MethodName"))
        use = _text(_child(props, "Use"))
        predefined = _text(_child(props, "Predefined"))
        obj["methodName"] = method_name
        obj["use"] = use.lower() == "true"
        obj["predefined"] = predefined.lower() == "true"
        obj["evidence"].append(
            evidence(rel, xml_path="/MetaDataObject/ScheduledJob/Properties/MethodName")
        )
        job_dir = os.path.join(root_dir, KIND_TO_DIR["ScheduledJob"], name)
        schedule_abs = os.path.join(job_dir, "Ext", "Schedule.xml")
        if os.path.isfile(schedule_abs):
            schedule_rel = os.path.relpath(schedule_abs, root_dir).replace(os.sep, "/")
            obj["scheduleFile"] = schedule_rel
            obj["evidence"].append(evidence(schedule_rel, xml_path="/Schedule", note="расписание задания"))

    elif kind == "ExchangePlan":
        plan_dir = os.path.join(os.path.dirname(path), name, "Ext", "Content.xml")
        if os.path.isfile(plan_dir):
            content_rel = os.path.relpath(plan_dir, root_dir).replace(os.sep, "/")
            obj["contentFile"] = content_rel
            content_items: list[dict] = []
            try:
                croot = parse_xml_file(plan_dir, content_rel)
                for item in croot.iter():
                    if local_name(item.tag) != "Item":
                        continue
                    meta_el = _child(item, "Metadata")
                    ref_raw = _text(meta_el)
                    ref = parse_reference(ref_raw)
                    auto = _text(_child(item, "AutoRecord"))
                    if ref:
                        content_items.append(
                            {
                                "ref": ref_raw,
                                "kind": ref["kind"],
                                "name": ref["name"],
                                "autoRecord": auto,
                                "xmlPath": f"/ExchangePlanContent/Item[Metadata='{ref_raw}']/Metadata",
                            }
                        )
                obj["content"] = content_items
                if content_items:
                    first = content_items[0]["xmlPath"]
                    obj["evidence"].append(
                        evidence(content_rel, xml_path=first, note="состав плана обмена")
                    )
            except XmlParseError:
                obj["contentError"] = content_rel
        plan_dir_obj = os.path.join(os.path.dirname(path), name, "Ext", "ObjectModule.bsl")
        plan_dir_mgr = os.path.join(os.path.dirname(path), name, "Ext", "ManagerModule.bsl")
        obj["hasObjectModule"] = os.path.isfile(plan_dir_obj)
        obj["hasManagerModule"] = os.path.isfile(plan_dir_mgr)

    elif kind == "Subsystem":
        content: list[dict] = []
        content_elem = _child(props, "Content")
        if content_elem is not None:
            for ch in content_elem.iter():
                if ch is content_elem:
                    continue
                val = (ch.text or "").strip()
                if val and "." in val:
                    ref = parse_reference(val)
                    if ref:
                        content.append(
                            {
                                "ref": val,
                                "kind": ref["kind"],
                                "name": ref["name"],
                                "xmlPath": "/MetaDataObject/Subsystem/Properties/Content",
                            }
                        )
        if content:
            obj["content"] = content
        rel_parts = rel.replace("\\", "/").split("/")
        if rel_parts.count("Subsystems") > 1:
            obj["nested"] = True
        obj["evidence"].append(
            evidence(rel, xml_path="/MetaDataObject/Subsystem/Properties/Content")
        )

    elif kind == "Document":
        records: list[dict] = []
        reg_elem = _child(props, "RegisterRecords")
        if reg_elem is not None:
            for ch in reg_elem.iter():
                if ch is reg_elem:
                    continue
                val = (ch.text or "").strip()
                if val and "." in val:
                    ref = parse_reference(val)
                    if ref:
                        records.append(
                            {
                                "ref": val,
                                "kind": ref["kind"],
                                "name": ref["name"],
                                "xmlPath": "/MetaDataObject/Document/Properties/RegisterRecords",
                            }
                        )
        if records:
            obj["registerRecords"] = records
            obj["evidence"].append(
                evidence(
                    rel,
                    xml_path="/MetaDataObject/Document/Properties/RegisterRecords",
                    note="неявные движения регистров",
                )
            )

    elif kind == "CommonModule":
        # flags useful for context; keep small
        for flag in ("Server", "ClientManagedApplication", "ClientOrdinaryApplication", "ServerCall", "Privileged", "Global"):
            val = _text(_child(props, flag))
            if val:
                obj.setdefault("flags", {})[flag] = val.lower() == "true"

    if cache is not None and cache_key is not None:
        cache.put(cache_key, obj)
    return obj


def _discover_descriptor_files(root_dir: str) -> dict[str, list[tuple[str, str]]]:
    """Return {kind: [(abs_path, rel_path), ...]} for top-level descriptors."""
    result: dict[str, list[tuple[str, str]]] = {}
    try:
        entries = sorted(os.listdir(root_dir))
    except OSError:
        return result
    for entry in entries:
        abs_dir = os.path.join(root_dir, entry)
        if not os.path.isdir(abs_dir):
            continue
        kind = DIR_TO_KIND.get(entry)
        if not kind:
            continue
        files: list[tuple[str, str]] = []
        if kind == "Subsystem":
            for dirpath, dirnames, filenames in os.walk(abs_dir):
                dirnames.sort()
                rel_dir = os.path.relpath(dirpath, abs_dir).replace(os.sep, "/")
                parts = [] if rel_dir == "." else rel_dir.split("/")
                if any(p in ("Ext", "Forms", "Templates") for p in parts):
                    dirnames[:] = []
                    continue
                # Descriptor files live in Subsystems/, or nested .../Subsystems/
                if dirpath == abs_dir or os.path.basename(dirpath) == "Subsystems":
                    for fname in sorted(filenames):
                        if fname.lower().endswith(".xml"):
                            full = os.path.join(dirpath, fname)
                            files.append((full, os.path.relpath(full, root_dir).replace(os.sep, "/")))
                # do not descend into Ext/Forms/Templates; keep descending into nested Subsystems dirs
                dirnames[:] = [d for d in dirnames if d != "Ext" and d != "Forms" and d != "Templates"]
        else:
            try:
                for fname in sorted(os.listdir(abs_dir)):
                    if fname.lower().endswith(".xml"):
                        full = os.path.join(abs_dir, fname)
                        if os.path.isfile(full):
                            files.append((full, os.path.relpath(full, root_dir).replace(os.sep, "/")))
            except OSError:
                pass
        if files:
            result[kind] = files
    return result


def _classify_module(rel: str) -> dict | None:
    """Classify a BSL module path relative to its configuration root."""
    parts = rel.replace("\\", "/").split("/")
    if len(parts) < 2 or not parts[-1].lower().endswith(".bsl"):
        return None
    fname = parts[-1]
    stem = fname[:-4]
    # root configuration modules: Ext/SessionModule.bsl etc.
    if len(parts) == 2 and parts[0] == "Ext":
        return {
            "kind": "ConfigurationModule",
            "name": stem,
            "qualifiedName": f"Configuration.{stem}",
            "owner": "Configuration",
            "file": rel,
            "nameSuffix": stem,
        }
    if parts[0] == "CommonModules" and len(parts) == 4 and parts[2] == "Ext":
        name = parts[1]
        return {
            "kind": "CommonModule",
            "name": name,
            "qualifiedName": f"CommonModule.{name}",
            "owner": object_id("CommonModule", name),
            "file": rel,
            "nameSuffix": "",
        }
    if parts[0] == "CommonForms" and len(parts) == 5 and parts[2] == "Ext" and parts[3] == "Form":
        name = parts[1]
        return {
            "kind": "FormModule",
            "name": f"{name}.FormModule",
            "qualifiedName": f"CommonForm.{name}.FormModule",
            "owner": object_id("CommonForm", name),
            "form": name,
            "file": rel,
            "nameSuffix": "FormModule",
        }
    dir_name = parts[0]
    kind = DIR_TO_KIND.get(dir_name)
    if kind and len(parts) >= 4:
        obj_name = parts[1]
        # <Dir>/<Obj>/Ext/<Module>.bsl
        if len(parts) == 4 and parts[2] == "Ext":
            return {
                "kind": stem,
                "name": stem,
                "qualifiedName": f"{kind}.{obj_name}.{stem}",
                "owner": object_id(kind, obj_name),
                "file": rel,
                "nameSuffix": stem,
            }
        # <Dir>/<Obj>/Forms/<Form>/Ext/Form/Module.bsl
        if len(parts) == 7 and parts[2] == "Forms" and parts[4] == "Ext" and parts[5] == "Form":
            form_name = parts[3]
            return {
                "kind": "FormModule",
                "name": f"{obj_name}.{form_name}.FormModule",
                "qualifiedName": f"{kind}.{obj_name}.Form.{form_name}.FormModule",
                "owner": object_id(kind, obj_name),
                "form": form_name,
                "file": rel,
                "nameSuffix": "FormModule",
            }
    return None


def _discover_modules(root_dir: str, extension: str | None) -> list[dict]:
    modules: list[dict] = []
    skip_dirs = {"CommonPictures", "CommonTemplates", "WSReferences"}
    for dirpath, dirnames, filenames in os.walk(root_dir):
        rel_dir = os.path.relpath(dirpath, root_dir).replace(os.sep, "/")
        parts = [] if rel_dir == "." else rel_dir.split("/")
        # do not descend into extensions when walking main root
        if not extension and len(parts) == 0:
            dirnames[:] = [d for d in dirnames if d != "Extensions"]
        if parts and parts[0] in skip_dirs:
            dirnames[:] = []
            continue
        # skip huge template/picture payload directories
        dirnames[:] = [
            d
            for d in sorted(dirnames)
            if d not in ("Templates", "Pictures") and not d.lower().endswith(".bin")
        ]
        for fname in sorted(filenames):
            if not fname.lower().endswith(".bsl"):
                continue
            rel = os.path.join(rel_dir, fname).replace(os.sep, "/") if rel_dir != "." else fname
            info = _classify_module(rel)
            if not info:
                continue
            info["id"] = module_id(info["qualifiedName"], extension)
            info["evidence"] = [evidence(rel)]
            info["procedures"] = []
            if extension:
                info["extension"] = extension
            modules.append(info)
    modules.sort(key=lambda m: m["id"])
    return modules


def _resolve_focus_descriptor(descriptors: list[dict], focus: str, scope: str | None) -> tuple[dict | None, str]:
    raw = (focus or scope or "").strip()
    if scope and not focus:
        raw = f"Subsystem.{scope}"
    if not raw:
        return None, ""
    if raw.startswith("object:"):
        raw = raw[len("object:") :]
    if ":" in raw and "." not in raw:
        raw = raw.replace(":", ".", 1)
    if "." in raw:
        kind, name = raw.split(".", 1)
        for d in descriptors:
            if d["kind"].lower() == kind.lower() and d["name"].lower() == name.lower():
                return d, f"{d['kind']}.{d['name']}"
    # bare name
    matches = [d for d in descriptors if d["name"].lower() == raw.lower()]
    if not matches:
        # qualified object id with prefix like HTTPService.Exchange already handled; try suffix
        matches = [d for d in descriptors if d["id"].lower().endswith(raw.lower())]
    if matches:
        matches.sort(key=lambda d: (d["kind"] != "Subsystem", d["id"]))
        d = matches[0]
        return d, f"{d['kind']}.{d['name']}"
    return None, raw


def _handler_module_ref(obj: dict) -> dict | None:
    raw = ""
    if obj.get("kind") == "EventSubscription":
        raw = obj.get("handler") or ""
    elif obj.get("kind") == "ScheduledJob":
        raw = obj.get("methodName") or ""
    if not raw:
        return None
    parts = raw.split(".")
    if len(parts) >= 3 and parts[0] == "CommonModule":
        return {"kind": "CommonModule", "name": parts[1], "raw": f"CommonModule.{parts[1]}"}
    if raw.startswith("CommonModule.") and len(parts) == 2:
        return {"kind": "CommonModule", "name": parts[1], "raw": raw}
    return None


def _closure_refs(obj: dict) -> list[dict]:
    refs: list[dict] = []
    for key in ("typeRefs", "sourceRefs", "content", "registerRecords"):
        for ref in obj.get(key) or []:
            if isinstance(ref, dict) and ref.get("kind") and ref.get("name"):
                refs.append(ref)
    h = _handler_module_ref(obj)
    if h:
        refs.append(h)
    return refs


def index_configuration(
    root: str,
    *,
    focus: str | None = None,
    scope: str | None = None,
    metadata_only: bool = True,
    cache_dir: str | None = None,
    include_extensions: bool = True,
    depth: int = 2,
) -> dict:
    """Build the evidence graph for a 1C XML dump.

    Raises XmlParseError for invalid XML in parsed metadata files, FileReadError
    for unreadable sources, ValueError for invalid cache location.
    """
    root_abs = os.path.abspath(root)
    config_path = os.path.join(root_abs, "Configuration.xml")
    if not os.path.isfile(config_path):
        raise XmlParseError(config_path, "Configuration.xml", "файл не найден")
    cfg = _parse_configuration_file(config_path, "Configuration.xml")
    if cfg["isExtension"]:
        # root is an extension, primary name unavailable
        cfg["rootIsExtension"] = True

    cache = None
    if cache_dir:
        ensure_cache_outside_root(cache_dir, root_abs)
        cache = AnalysisCache(cache_dir)

    # roots to index: main + Extensions/*/Configuration.xml
    roots: list[dict] = [
        {
            "dir": root_abs,
            "extension": cfg["name"] if cfg["isExtension"] else None,
            "root_id": "main",
            "config": cfg,
            "rel_prefix": "",
        }
    ]
    extensions: list[str] = []
    if cfg["isExtension"]:
        extensions.append(cfg["name"])
    else:
        ext_base = os.path.join(root_abs, "Extensions")
        if include_extensions and os.path.isdir(ext_base):
            for name in sorted(os.listdir(ext_base)):
                ext_dir = os.path.join(ext_base, name)
                ext_cfg_path = os.path.join(ext_dir, "Configuration.xml")
                if not os.path.isfile(ext_cfg_path):
                    continue
                ext_cfg = _parse_configuration_file(
                    ext_cfg_path, os.path.relpath(ext_cfg_path, root_abs).replace(os.sep, "/")
                )
                ext_name = ext_cfg["name"] or name
                extensions.append(ext_name)
                roots.append(
                    {
                        "dir": ext_dir,
                        "extension": ext_name,
                        "root_id": f"ext:{ext_name}",
                        "config": ext_cfg,
                        "rel_prefix": os.path.relpath(ext_dir, root_abs).replace(os.sep, "/") + "/",
                    }
                )

    omissions: list[dict] = []
    scoped = bool(focus or scope)

    all_objects: list[dict] = []
    all_modules: list[dict] = []
    actual_counts: Counter = Counter()

    for rinfo in roots:
        rdir = rinfo["dir"]
        extension = rinfo["extension"]
        rel_prefix = rinfo.get("rel_prefix", "")
        descriptors_by_kind = _discover_descriptor_files(rdir)
        flat_descriptors: list[dict] = []
        for kind, entries in descriptors_by_kind.items():
            for abs_path, rel in entries:
                name = os.path.splitext(os.path.basename(abs_path))[0]
                nested = kind == "Subsystem" and os.path.basename(os.path.dirname(abs_path)) != "Subsystems" and os.path.dirname(abs_path) != os.path.join(rdir, "Subsystems")
                # clean nested flag determination: nested if path has nested 'Subsystems' component
                rel_parts = rel.split("/")
                nested = kind == "Subsystem" and rel_parts.count("Subsystems") > 1
                flat_descriptors.append(
                    {
                        "kind": kind,
                        "dir_kind": kind,
                        "name": name,
                        "abs": abs_path,
                        "rel": rel,
                        "extension": extension,
                        "root_id": rinfo["root_id"],
                        "root_dir": rdir,
                        "nested": nested,
                    }
                )
        flat_descriptors.sort(key=lambda d: (d["kind"], d["rel"]))

        selected: list[dict] = []
        if not scoped:
            selected = flat_descriptors
        else:
            focused, focus_label = _resolve_focus_descriptor(flat_descriptors, focus or "", scope)
            if focused is None:
                if extension is not None and not cfg.get("rootIsExtension"):
                    # extension root has no match for the focus object of the main configuration
                    continue
                raise LookupError(f"Фокус не найден в выгрузке: {focus or scope!r}")
            by_key = {(d["kind"].lower(), d["name"].lower()): d for d in flat_descriptors}
            queue = [(focused, 0)]
            seen_paths: set[str] = set()
            while queue:
                item, level = queue.pop(0)
                if item["abs"] in seen_paths:
                    continue
                seen_paths.add(item["abs"])
                selected.append(item)
                if level >= depth:
                    continue
                try:
                    probe = _parse_metadata_object(
                        item["abs"], rel_prefix + item["rel"], item["dir_kind"], item["root_dir"],
                        item["extension"], cache=cache, root_id=item["root_id"],
                    )
                except XmlParseError:
                    raise
                for ref in _closure_refs(probe):
                    key = (ref["kind"].lower(), ref["name"].lower())
                    target = by_key.get(key)
                    if target and target["abs"] not in seen_paths:
                        queue.append((target, level + 1))
                    elif target is None and ref["kind"] in KIND_TO_DIR:
                        omissions.append(
                            {
                                "kind": "unresolvedReference",
                                "reason": f"Объект {ref['raw']} указан в {item['rel']}, но не найден в описателях выгрузки",
                                "path": item["rel"],
                            }
                        )
            selected.sort(key=lambda d: (d["kind"], d["rel"]))

        for desc in selected:
            obj = _parse_metadata_object(
                desc["abs"], rel_prefix + desc["rel"], desc["dir_kind"], desc["root_dir"],
                desc["extension"], cache=cache, root_id=desc["root_id"],
            )
            if desc.get("nested") and obj.get("kind") == "Subsystem":
                obj["nested"] = True
            all_objects.append(obj)
            actual_counts[obj["kind"]] += 1

        # modules are always discovered by path (no BSL parsing here)
        modules = _discover_modules(rdir, extension)
        if rel_prefix:
            for _m in modules:
                _m["file"] = rel_prefix + _m["file"]
                _m["evidence"] = [dict(ev, file=rel_prefix + ev["file"]) for ev in _m.get("evidence", [])]
        all_modules.extend(modules)

    # additional omissions for unsupported WebService tracing
    for obj in all_objects:
        if obj.get("kind") == "WebService":
            ops = obj.get("operations") or []
            if ops:
                for op in ops:
                    omissions.append(
                        {
                            "kind": "unsupportedTracing",
                            "reason": "Операции web-сервисов (SOAP) не трассируются в v1",
                            "path": obj["evidence"][0]["file"],
                            "objectId": obj["id"],
                            "operation": op,
                        }
                    )
            else:
                omissions.append(
                    {
                        "kind": "unsupportedTracing",
                        "reason": "Операции web-сервисов (SOAP) не трассируются в v1",
                        "path": obj["evidence"][0]["file"],
                        "objectId": obj["id"],
                    }
                )

    if scoped:
        omissions.append(
            {
                "kind": "outOfScope",
                "reason": "Выборочный анализ: объекты вне фокуса/области анализа не загружались",
                "path": "analysisScope",
                "detail": f"focus={focus or scope}; depth={depth}",
            }
        )

    # statistics and deterministic ordering
    all_objects.sort(key=lambda o: o["id"])
    all_modules.sort(key=lambda m: m["id"])
    omissions.sort(
        key=lambda o: (
            str(o.get("kind", "")),
            str(o.get("path", "")),
            str(o.get("objectId", "")),
            str(o.get("operation", "")),
            str(o.get("reason", "")),
        )
    )
    # remove duplicate omissions
    seen_om: set[str] = set()
    unique_omissions: list[dict] = []
    for om in omissions:
        key = repr(sorted(om.items()))
        if key not in seen_om:
            seen_om.add(key)
            unique_omissions.append(om)

    nested_subsystems = sum(
        1 for o in all_objects if o.get("kind") == "Subsystem" and o.get("nested")
    )
    main_objects = [o for o in all_objects if not o.get("extension")]
    main_counts = Counter(o["kind"] for o in main_objects if not o.get("nested"))
    analysis_scope = {
        "mode": "scoped" if scoped else "full",
        "focus": (focus or scope) if scoped else None,
        "depth": depth if scoped else None,
        "metadataOnly": bool(metadata_only),
    }
    configuration = {
        "name": cfg["name"],
        "version": cfg["version"],
        "compatibilityMode": cfg["compatibilityMode"],
        "configurationExtensionCompatibilityMode": cfg.get("configurationExtensionCompatibilityMode", ""),
        "scriptVariant": cfg["scriptVariant"],
        "synonym": cfg["synonym"],
        "root": root_abs,
        "rootIsExtension": bool(cfg.get("rootIsExtension")),
        "dumpInfoPresent": os.path.isfile(os.path.join(root_abs, "ConfigDumpInfo.xml")),
        "extensions": sorted(extensions),
        "declaredObjectTypes": cfg["declaredObjectTypes"],
        "declaredObjectCount": cfg["declaredObjectCount"],
        "declaredCounts": cfg["declaredCounts"],
        "stats": {
            "objectTypes": len({o["kind"] for o in all_objects}),
            "objects": len(all_objects),
            "mainObjects": len(main_objects),
            "nestedSubsystems": nested_subsystems,
            "counts": dict(sorted(Counter(o["kind"] for o in all_objects).items())),
            "mainCounts": dict(sorted(main_counts.items())),
            "modules": len(all_modules),
        },
        "analysisScope": analysis_scope,
        "staticAnalysis": True,
        "tool": "archify-1c",
        "schemaVersion": SCHEMA_VERSION,
    }

    return {
        "schemaVersion": SCHEMA_VERSION,
        "configuration": configuration,
        "objects": all_objects,
        "modules": all_modules,
        "procedures": [],
        "edges": [],
        "omissions": unique_omissions,
    }
