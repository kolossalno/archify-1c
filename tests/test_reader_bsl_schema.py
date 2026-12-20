import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from archify1c import bsl, files  # noqa: E402
from archify1c.schema import SCHEMA_VERSION, check_graph  # noqa: E402

FIX = ROOT / "fixtures"


class TestReader(unittest.TestCase):
    def test_decode_encodings(self):
        self.assertEqual(files.decode_bytes("Привет".encode("utf-8"))[0], "Привет")
        self.assertEqual(files.decode_bytes("Привет".encode("utf-8-sig"))[0], "Привет")
        self.assertEqual(files.decode_bytes("Привет".encode("utf-16"))[0].lstrip("\ufeff"), "Привет")
        self.assertEqual(files.decode_bytes("Привет".encode("cp1251"))[0], "Привет")

    def test_fixture_encodings_read_only(self):
        bsl_path = FIX / "encodings" / "CommonModules" / "РусскийМодуль" / "Ext" / "Module.bsl"
        before = (bsl_path.read_bytes(), bsl_path.stat().st_mtime_ns)
        text, enc = files.read_text(str(bsl_path))
        self.assertEqual(enc, "windows-1251")
        self.assertIn("Привет, мир", text)
        self.assertIn("Процедура ПриветМир", text)
        after = (bsl_path.read_bytes(), bsl_path.stat().st_mtime_ns)
        self.assertEqual(before, after)
        bom_path = FIX / "encodings" / "CommonModules" / "БомМодуль" / "Ext" / "Module.bsl"
        text2, enc2 = files.read_text(str(bom_path))
        self.assertEqual(enc2, "utf-8-bom")
        self.assertIn("Привет, мир", text2)

    def test_retry_on_transient_lock(self):
        target = FIX / "base" / "Configuration.xml"
        real_open = open
        calls = {"n": 0}

        def flaky_open(path, mode="r", *args, **kwargs):
            if calls["n"] == 0:
                calls["n"] += 1
                raise PermissionError(13, "sharing violation")
            return real_open(path, mode, *args, **kwargs)

        with mock.patch("builtins.open", side_effect=flaky_open):
            data = files.read_bytes(str(target), retries=2, delay=0.0)
        self.assertGreater(len(data), 100)
        self.assertEqual(calls["n"], 1)

    def test_snapshot_tree(self):
        root = FIX / "base"
        snap1 = files.snapshot_tree(str(root))
        snap2 = files.snapshot_tree(str(root))
        self.assertTrue(files.tree_unchanged(snap1, snap2))
        self.assertFalse(snap1["truncated"])


class TestBsl(unittest.TestCase):
    def test_comments_strings_and_queries_ignored(self):
        text = (
            "// РегистрыСведений.Комментарий.СоздатьМенеджерЗаписи()\n"
            "Процедура Тест(Парам) Экспорт\n"
            "    Стр = \"РегистрыСведений.ВСтроке.СоздатьМенеджерЗаписи()\";\n"
            "    Запрос.Текст = \"ВЫБРАТЬ * ИЗ РегистрСведений.КурсыВалют\";\n"
            "    М = РегистрыСведений.КурсыВалют.СоздатьМенеджерЗаписи();\n"
            "    ОбщегоНазначения.ЗначениеРеквизитаОбъекта(Парам, \"Х\");\n"
            "    Выполнить(Стр);\n"
            "КонецПроцедуры\n"
        )
        a = bsl.analyze_bsl(text, "CommonModule.Тест")
        self.assertEqual([p["name"] for p in a["procedures"]], ["Тест"])
        self.assertEqual(a["procedures"][0]["lineStart"], 2)
        self.assertEqual(a["procedures"][0]["lineEnd"], 8)
        self.assertEqual([r["register"] for r in a["registerWrites"]], ["КурсыВалют"])
        self.assertEqual(a["registerWrites"][0]["line"], 5)
        self.assertEqual([r["register"] for r in a["registerReads"]], ["КурсыВалют"])
        self.assertEqual(a["registerReads"][0]["mechanism"], "query")
        self.assertIn("РегистрСведений.КурсыВалют", a["registerReads"][0]["snippet"])
        calls = [(c["module"], c["method"]) for c in a["calls"]]
        self.assertIn(("ОбщегоНазначения", "ЗначениеРеквизитаОбъекта"), calls)
        self.assertNotIn("Комментарий", str(a["registerWrites"]))
        self.assertNotIn("ВСтроке", str(a["registerReads"]))
        self.assertEqual([d["name"] for d in a["dynamicCalls"]], ["Выполнить"])

    def test_annotations_and_movements(self):
        text = (
            "&После(\"ПередЗаписью\")\n"
            "Процедура Расш1_После(Отказ) Экспорт\n"
            "    Движения.ТоварыНаСкладах.Записать();\n"
            "КонецПроцедуры\n"
        )
        a = bsl.analyze_bsl(text, "Document.Заказ.ObjectModule")
        self.assertEqual(len(a["annotations"]), 1)
        self.assertEqual(a["annotations"][0]["kind"], "after")
        self.assertEqual(a["annotations"][0]["target"], "ПередЗаписью")
        self.assertEqual(a["annotations"][0]["procedure"], "Расш1_После")
        self.assertEqual(a["registerWrites"][0]["register"], "ТоварыНаСкладах")
        self.assertEqual(a["registerWrites"][0]["mechanism"], "Движения")


class TestSchema(unittest.TestCase):
    def graph(self):
        return {
            "schemaVersion": SCHEMA_VERSION,
            "configuration": {"name": "T", "root": "/tmp", "analysisScope": {"mode": "full"}},
            "objects": [{"id": "object:Catalog.A", "kind": "Catalog", "name": "A", "evidence": []}],
            "modules": [{"id": "module:CommonModule.M", "kind": "CommonModule", "name": "M", "evidence": []}],
            "procedures": [{"id": "procedure:CommonModule.M.P", "name": "P", "evidence": []}],
            "edges": [{
                "id": "edge:calls:procedure:CommonModule.M.P->object:Catalog.A",
                "from": "procedure:CommonModule.M.P", "to": "object:Catalog.A",
                "kind": "calls", "confidence": "confirmed",
                "evidence": [{"file": "CommonModules/M/Ext/Module.bsl", "lines": {"from": 1, "to": 1}}],
            }],
            "omissions": [],
        }

    def test_valid_graph(self):
        res = check_graph(self.graph())
        self.assertTrue(res["valid"], res["errors"])

    def test_confirmed_edge_requires_evidence(self):
        g = self.graph()
        g["edges"][0]["evidence"] = []
        res = check_graph(g)
        self.assertFalse(res["valid"])
        self.assertIn("confirmedWithoutEvidence", [e["code"] for e in res["errors"]])

    def test_unresolved_edge_requires_omission(self):
        g = self.graph()
        g["edges"][0]["confidence"] = "unresolved"
        res = check_graph(g)
        self.assertFalse(res["valid"])
        self.assertIn("unresolvedNotOmitted", [e["code"] for e in res["errors"]])
        g["omissions"] = [{"kind": "unresolvedCall", "reason": "test", "edgeId": g["edges"][0]["id"]}]
        res2 = check_graph(g)
        self.assertTrue(res2["valid"], res2["errors"])

    def test_dangling_duplicate_and_version(self):
        g = self.graph()
        g["edges"][0]["to"] = "object:Missing"
        g["schemaVersion"] = "0.0"
        g["objects"].append(dict(g["objects"][0]))
        res = check_graph(g)
        codes = [e["code"] for e in res["errors"]]
        self.assertIn("danglingEdge", codes)
        self.assertIn("schemaVersion", codes)
        self.assertIn("duplicateId", codes)

    def test_missing_fields(self):
        res = check_graph({"schemaVersion": SCHEMA_VERSION})
        self.assertFalse(res["valid"])
        self.assertTrue(any(e["code"] == "missingField" for e in res["errors"]))


if __name__ == "__main__":
    unittest.main()
