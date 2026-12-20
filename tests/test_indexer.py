import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import common
from archify1c import indexer as idx
from archify1c.cache import CacheError
from archify1c.indexer import XmlParseError, index_configuration
from archify1c.schema import check_graph
from archify1c.util import write_json


class IndexerBaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = common.FIXTURES / "base"
        cls.graph = index_configuration(str(cls.root), metadata_only=True)
        cls.by_id = {o["id"]: o for o in cls.graph["objects"]}

    def test_inventory_counts_and_properties(self):
        g = self.graph
        cfg = g["configuration"]
        self.assertEqual(cfg["name"], "ТестоваяКонфигурация")
        self.assertEqual(cfg["version"], "1.0.0.1")
        self.assertEqual(cfg["compatibilityMode"], "Version8_3_24")
        self.assertTrue(cfg["dumpInfoPresent"])
        self.assertEqual(len(g["objects"]), 18)
        counts = cfg["stats"]["mainCounts"]
        self.assertEqual(counts["Catalog"], 1)
        self.assertEqual(counts["Document"], 1)
        self.assertEqual(counts["CommonModule"], 6)
        self.assertEqual(counts["WebService"], 1)
        cat = self.by_id["object:Catalog.Товары"]
        self.assertIn("Артикул", cat["attributes"])
        self.assertIn("Штрихкоды", cat["tabularSections"])
        doc = self.by_id["object:Document.Заказ"]
        self.assertIn("Контрагент", doc["attributes"])
        self.assertIn("Товары", doc["tabularSections"])
        self.assertIn("ФормаДокумента", doc["forms"])
        self.assertEqual(doc["registerRecords"][0]["kind"], "AccumulationRegister")
        self.assertEqual(doc["registerRecords"][0]["name"], "ТоварыНаСкладах")

    def test_structured_properties(self):
        dt = self.by_id["object:DefinedType.ВерсионируемыеДанныеОбъект"]
        self.assertIn("cfg:CatalogObject.Товары", dt["types"])
        self.assertIn("cfg:DocumentObject.Заказ", dt["types"])
        sub = self.by_id["object:EventSubscription.ЗаписатьВерсиюОбъекта"]
        self.assertEqual(sub["event"], "BeforeWrite")
        self.assertEqual(sub["handler"], "CommonModule.ВерсионированиеОбъектовСобытия.ЗаписатьВерсиюОбъекта")
        self.assertEqual(sub["sourceRefs"][0]["kind"], "DefinedType")
        self.assertEqual(sub["sourceRefs"][0]["name"], "ВерсионируемыеДанныеОбъект")

    def test_http_service_and_job_and_plan(self):
        svc = self.by_id["object:HTTPService.Exchange"]
        self.assertEqual(svc["rootUrl"], "exchange")
        routes = {t["name"]: t for t in svc["urlTemplates"]}
        self.assertEqual(routes["ПараметрыИБ"]["template"], "/{Версия}/GetIBParameters")
        method = routes["ПараметрыИБ"]["methods"][0]
        self.assertEqual(method["httpMethod"], "GET")
        self.assertEqual(method["handler"], "ПолучитьПараметрыИБ_GET")
        job = self.by_id["object:ScheduledJob.ЗагрузкаКурсовВалют"]
        self.assertEqual(job["methodName"], "CommonModule.РаботаСКурсамиВалют.ЗагрузитьАктуальныйКурс")
        self.assertTrue(job["use"])
        self.assertEqual(job["scheduleFile"], "ScheduledJobs/ЗагрузкаКурсовВалют/Ext/Schedule.xml")
        plan = self.by_id["object:ExchangePlan.АвтономнаяРабота"]
        refs = {c["ref"] for c in plan["content"]}
        self.assertEqual(refs, {"Document.Заказ", "Catalog.Товары", "InformationRegister.КурсыВалют"})
        self.assertTrue(plan["hasObjectModule"])
        ws = self.by_id["object:WebService.LegacyService"]
        self.assertEqual(ws["operations"], ["Sync"])
        self.assertFalse(ws["supportedTracing"])

    def test_evidence_paths_exist_and_relative(self):
        for obj in self.graph["objects"]:
            for ev in obj.get("evidence", []):
                self.assertFalse(os.path.isabs(ev["file"]))
                self.assertTrue((self.root / ev["file"]).is_file(), ev["file"])
                if ev.get("xmlPath"):
                    self.assertTrue(ev["xmlPath"].startswith("/"))

    def test_metadata_only_does_not_parse_bsl(self):
        self.assertEqual(self.graph["procedures"], [])
        self.assertTrue(all(m["procedures"] == [] for m in self.graph["modules"]))
        mods = {m["qualifiedName"]: m for m in self.graph["modules"]}
        self.assertIn("HTTPService.Exchange.Module", mods)
        self.assertIn("CommonModule.ЗаказыСервер", mods)
        self.assertIn("Document.Заказ.Form.ФормаДокумента.FormModule", mods)
        self.assertIn("Document.Заказ.ObjectModule", mods)

    def test_omissions_and_schema(self):
        self.assertTrue(check_graph(self.graph)["valid"])
        ws_om = [o for o in self.graph["omissions"] if o["kind"] == "unsupportedTracing"]
        self.assertEqual(len(ws_om), 1)
        self.assertEqual(ws_om[0]["operation"], "Sync")
        self.assertEqual(ws_om[0]["objectId"], "object:WebService.LegacyService")

    def test_deterministic_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, "a.json")
            b = os.path.join(tmp, "b.json")
            write_json(a, self.graph)
            write_json(b, index_configuration(str(self.root), metadata_only=True))
            self.assertEqual(Path(a).read_bytes(), Path(b).read_bytes())


class IndexerSpecialTests(unittest.TestCase):
    def test_cfe_extension_objects_and_paths(self):
        base = common.FIXTURES / "cfe"
        g = index_configuration(str(base))
        self.assertEqual(g["configuration"]["extensions"], ["Расширение1"])
        by_id = {o["id"]: o for o in g["objects"]}
        ext_doc = by_id["object:Расширение1:Document.Заказ"]
        self.assertEqual(ext_doc["extension"], "Расширение1")
        self.assertTrue(ext_doc["adopted"])
        self.assertEqual(ext_doc["sourceObject"], "object:Document.Заказ")
        self.assertTrue(ext_doc["evidence"][0]["file"].startswith("Extensions/Расширение1/"))
        ext_own = by_id["object:Расширение1:Catalog.Дополнительный"]
        self.assertEqual(ext_own["extension"], "Расширение1")
        self.assertFalse(ext_own["adopted"])
        mods = {m["id"]: m for m in g["modules"]}
        ext_mod = mods["module:Расширение1:Document.Заказ.ObjectModule"]
        self.assertTrue(ext_mod["file"].startswith("Extensions/Расширение1/"))
        self.assertTrue((base / ext_mod["file"]).is_file())

    def test_damaged_xml_raises_with_path(self):
        with self.assertRaises(XmlParseError) as cm:
            index_configuration(str(common.FIXTURES / "damaged"))
        self.assertEqual(cm.exception.rel, "Catalogs/Битый.xml")
        self.assertIn("Некорректный XML", str(cm.exception))

    def test_encodings_index_and_trace(self):
        root = common.FIXTURES / "encodings"
        g = index_configuration(str(root))
        names = {o["name"] for o in g["objects"]}
        self.assertIn("РусскийМодуль", names)
        self.assertIn("БомМодуль", names)
        # read_text preserves cp1251 and utf-8-bom
        from archify1c.files import read_text
        text, enc = read_text(str(root / "CommonModules/РусскийМодуль/Ext/Module.bsl"))
        self.assertEqual(enc, "windows-1251")
        self.assertIn("Привет, мир", text)
        from archify1c.tracer import build_trace
        tr = build_trace(str(root))
        procs = {p["name"]: p for p in tr["procedures"]}
        self.assertIn("ПриветМир", procs)
        self.assertIn("Привет, мир", procs["ПриветМир"]["evidence"][0]["snippet"])

    def test_scope_focus_does_not_read_extra_files(self):
        base = common.FIXTURES / "base"
        reads = []
        real_read = idx.read_bytes

        def spy(path, *args, **kwargs):
            rel = os.path.relpath(str(path), str(base)).replace(os.sep, "/")
            reads.append(rel)
            return real_read(path, *args, **kwargs)

        with mock.patch.object(idx, "read_bytes", side_effect=spy):
            g = index_configuration(str(base), focus="HTTPService.Exchange", depth=2)
        self.assertTrue(any(r == "HTTPServices/Exchange.xml" for r in reads))
        self.assertFalse(any(r.endswith(".bsl") for r in reads), reads)
        self.assertFalse(any(r.startswith("Catalogs/") for r in reads), reads)
        self.assertFalse(any(r.startswith("CommonModules/") for r in reads), reads)
        object_ids = {o["id"] for o in g["objects"]}
        self.assertEqual(object_ids, {"object:HTTPService.Exchange"})
        self.assertTrue(any(o["kind"] == "outOfScope" for o in g["omissions"]))
        self.assertEqual(g["configuration"]["analysisScope"]["mode"], "scoped")

    def test_scope_subsystem_closure(self):
        g = index_configuration(str(common.FIXTURES / "base"), focus="Subsystem.Продажи", depth=2)
        ids = {o["id"] for o in g["objects"]}
        self.assertIn("object:Subsystem.Продажи", ids)
        self.assertIn("object:Catalog.Товары", ids)
        self.assertIn("object:Document.Заказ", ids)
        self.assertIn("object:AccumulationRegister.ТоварыНаСкладах", ids)
        self.assertIn("object:HTTPService.Exchange", ids)

    def test_cache_outside_root_and_reject_inside(self):
        base = common.FIXTURES / "base"
        before = common.files.snapshot_tree(str(base)) if hasattr(common, "files") else None
        with tempfile.TemporaryDirectory() as tmp:
            cache = os.path.join(tmp, "cache")
            g1 = index_configuration(str(base), cache_dir=cache)
            self.assertTrue(os.path.isdir(cache))
            self.assertTrue(any(os.scandir(cache)))
            g2 = index_configuration(str(base), cache_dir=cache)
            self.assertEqual(g1, g2)
            self.assertFalse(os.path.exists(os.path.join(str(base), "cache.json")))
            inside = os.path.join(str(base), ".archify1c_cache")
            with self.assertRaises(CacheError):
                index_configuration(str(base), cache_dir=inside)
            self.assertFalse(os.path.exists(inside))


if __name__ == "__main__":
    unittest.main()
