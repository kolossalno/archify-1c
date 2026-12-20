import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "archify1c.py"
ARCHIFY = ROOT / "vendor" / "archify" / "bin" / "archify.mjs"
XML1 = os.environ.get("ARCHIFY1C_XML1", r"C:\1CProj\arhify\xml1")
sys.path.insert(0, str(ROOT / "scripts"))

from archify1c import files as fmod  # noqa: E402
from archify1c.schema import check_graph  # noqa: E402


def run_cli(*args, timeout=240):
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(CLI), *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
    )


def parse_out(stdout: str) -> tuple[dict, dict]:
    summary, perf = {}, {}
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if "performance" in obj:
            perf = obj["performance"]
        else:
            summary.update(obj)
    return summary, perf


def edges(graph, kind=None, confidence=None):
    out = []
    for e in graph["edges"]:
        if kind and e["kind"] != kind:
            continue
        if confidence and e["confidence"] != confidence:
            continue
        out.append(e)
    return out


@unittest.skipUnless(
    os.path.isfile(os.path.join(XML1, "Configuration.xml")),
    f"эталонная выгрузка xml1 недоступна: {XML1} (приёмочная проверка пропущена)",
)
class Xml1AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)
        cls.snapshot_before = fmod.snapshot_tree(XML1)
        cls._http_graph = None
        cls._http_trace_path = None

    @classmethod
    def tearDownClass(cls):
        cls.tmpdir.cleanup()

    def _run_trace(self, focus: str, tag: str, depth: int = 1):
        out = self.tmp / f"trace-{tag}.json"
        started = time.perf_counter()
        proc = run_cli("trace", XML1, "--focus", focus, "--depth", str(depth), "--out", out, timeout=75)
        wall = time.perf_counter() - started
        self.assertEqual(proc.returncode, 0, proc.stderr[:1000] + proc.stdout[:500])
        summary, perf = parse_out(proc.stdout)
        elapsed = perf.get("elapsedSeconds", wall)
        self.assertLessEqual(elapsed, 60.0, f"{tag}: {elapsed}s > 60s")
        self.assertLessEqual(wall, 75.0, f"{tag}: wall {wall}s")
        graph = json.loads(out.read_text(encoding="utf-8"))
        check = check_graph(graph)
        self.assertTrue(check["valid"], check["errors"][:5])
        return graph, out, summary, elapsed

    def _http_trace(self):
        if self._http_graph is None:
            g, path, _, _ = self._run_trace("GET /exchange/{Версия}/GetIBParameters", "http", depth=1)
            type(self)._http_graph = g
            type(self)._http_trace_path = path
        return self._http_graph, self._http_trace_path

    def test_01_full_metadata_index(self):
        out = self.tmp / "index.json"
        started = time.perf_counter()
        proc = run_cli("index", XML1, "--out", out, "--metadata-only", timeout=220)
        wall = time.perf_counter() - started
        self.assertEqual(proc.returncode, 0, proc.stderr[:1000])
        summary, perf = parse_out(proc.stdout)
        elapsed = perf.get("elapsedSeconds", wall)
        peak = perf.get("peakMemoryMb", 0.0)
        self.assertLessEqual(elapsed, 180.0, f"full index {elapsed}s > 180s")
        self.assertLessEqual(peak, 1500.0, f"full index peak {peak} MB")
        g = json.loads(out.read_text(encoding="utf-8"))
        cfg = g["configuration"]
        self.assertEqual(cfg["name"], "ЗарплатаИУправлениеПерсоналомКОРП")
        self.assertEqual(cfg["version"], "3.1.30.15")
        self.assertEqual(cfg["compatibilityMode"], "Version8_3_24")
        self.assertEqual(cfg["extensions"], [])
        self.assertEqual(cfg["declaredObjectTypes"], 39)
        self.assertEqual(cfg["declaredObjectCount"], 10262)
        self.assertTrue(cfg["dumpInfoPresent"])
        main_counts = cfg["stats"]["mainCounts"]
        self.assertEqual(main_counts, cfg["declaredCounts"])
        self.assertEqual(sum(main_counts.values()), 10262)
        self.assertEqual(cfg["stats"]["nestedSubsystems"], 527)
        self.assertEqual(len(g["objects"]), 10262 + 527)
        self.assertEqual(cfg["stats"]["modules"], 10903)
        expected_keys = {
            "EventSubscription": 463, "HTTPService": 5, "ScheduledJob": 123,
            "CommonModule": 2037, "InformationRegister": 1119, "AccumulationRegister": 72,
            "CalculationRegister": 2, "ExchangePlan": 9, "WebService": 14,
        }
        for k, v in expected_keys.items():
            self.assertEqual(main_counts[k], v, k)
        kinds = {o["kind"] for o in g["omissions"]}
        self.assertEqual(kinds, {"unsupportedTracing"})
        self.assertEqual(len(g["omissions"]), 144)
        check = check_graph(g)
        self.assertTrue(check["valid"], check["errors"][:5])

    def test_02_scoped_http_trace_and_report(self):
        g, path = self._http_trace()
        cfg = g["configuration"]
        scope = cfg["analysisScope"]
        self.assertEqual(scope["mode"], "scoped")
        self.assertEqual(scope["focus"], "GET /exchange/{Версия}/GetIBParameters")
        self.assertEqual(scope["depth"], 1)
        route_edges = [e for e in edges(g, "handlesRoute", "confirmed")
                       if "GetIBParameters" in (e.get("note") or "") or "GetIBParameters" in e["from"]]
        self.assertTrue(route_edges)
        edge = route_edges[0]
        self.assertEqual(edge["to"], "procedure:HTTPService.Exchange.Module.ПолучитьПараметрыИБ_GET")
        files = {ev["file"] for ev in edge["evidence"]}
        self.assertIn("HTTPServices/Exchange.xml", files)
        self.assertIn("HTTPServices/Exchange/Ext/Module.bsl", files)
        bsl_ev = [ev for ev in edge["evidence"] if ev["file"].endswith(".bsl")][0]
        self.assertGreaterEqual(bsl_ev["lines"]["from"], 20)
        self.assertLessEqual(bsl_ev["lines"]["from"], 35)
        self.assertTrue((Path(XML1) / bsl_ev["file"]).is_file())
        self.assertTrue(any(o["kind"] == "outOfScope" for o in g["omissions"]))
        for e in g["edges"]:
            if e["confidence"] != "confirmed":
                continue
            for ev in e["evidence"]:
                self.assertTrue((Path(XML1) / ev["file"]).exists(), ev["file"])
        # report contains configuration context and omissions
        rep = self.tmp / "report-http"
        proc = run_cli("report", path, "--out-dir", rep)
        self.assertEqual(proc.returncode, 0, proc.stderr[:500])
        ev = (rep / "EVIDENCE.md").read_text(encoding="utf-8")
        for token in ["ЗарплатаИУправлениеПерсоналомКОРП", "3.1.30.15", "Version8_3_24",
                      "Расширения отсутствуют", "HTTPService.Exchange", "outOfScope", "OMISSIONS.md"]:
            self.assertIn(token, ev + (rep / "OMISSIONS.md").read_text(encoding="utf-8"), token)
        om = (rep / "OMISSIONS.md").read_text(encoding="utf-8")
        self.assertIn("GetIBParameters", om)
        self.assertIn("перехватчики расширений не анализировались", om)

    def test_03_scoped_subscription_trace(self):
        g, _, _, _ = self._run_trace("EventSubscription.ЗаписатьВерсиюОбъекта", "sub", depth=1)
        subs = edges(g, "subscribes", "confirmed")
        self.assertTrue(subs)
        e = subs[0]
        self.assertEqual(e["to"], "procedure:CommonModule.ВерсионированиеОбъектовСобытия.ЗаписатьВерсиюОбъекта")
        files = {ev["file"] for ev in e["evidence"]}
        self.assertIn("EventSubscriptions/ЗаписатьВерсиюОбъекта.xml", files)
        self.assertIn("CommonModules/ВерсионированиеОбъектовСобытия/Ext/Module.bsl", files)
        self.assertTrue(any(ev.get("xmlPath", "").endswith("/Handler") for ev in e["evidence"]))
        bsl_ev = [ev for ev in e["evidence"] if ev["file"].endswith(".bsl")][0]
        self.assertGreater(bsl_ev["lines"]["from"], 0)
        self.assertTrue(any(ed["kind"] == "usesDefinedType" and ed["confidence"] == "confirmed" for ed in g["edges"]))
        self.assertTrue(any(o["kind"] == "outOfScope" for o in g["omissions"]))
        self.assertEqual(g["configuration"]["extensions"], [])

    def test_04_scoped_job_trace(self):
        g, _, _, _ = self._run_trace("ScheduledJob.ЗагрузкаКурсовВалют", "job", depth=1)
        jobs = edges(g, "runsOnSchedule", "confirmed")
        self.assertTrue(jobs)
        e = jobs[0]
        self.assertEqual(e["from"], "object:ScheduledJob.ЗагрузкаКурсовВалют")
        self.assertEqual(e["to"], "procedure:CommonModule.РаботаСКурсамиВалют.ЗагрузитьАктуальныйКурс")
        files = {ev["file"] for ev in e["evidence"]}
        self.assertIn("ScheduledJobs/ЗагрузкаКурсовВалют.xml", files)
        self.assertIn("ScheduledJobs/ЗагрузкаКурсовВалют/Ext/Schedule.xml", files)
        self.assertIn("CommonModules/РаботаСКурсамиВалют/Ext/Module.bsl", files)
        self.assertTrue(any(o["kind"] == "outOfScope" for o in g["omissions"]))

    def test_05_scoped_plan_trace(self):
        g, _, _, _ = self._run_trace("ExchangePlan.АвтономнаяРабота", "plan", depth=1)
        content = edges(g, "exchangeContent", "confirmed")
        self.assertGreaterEqual(len(content), 100)
        self.assertTrue(all(any(ev["file"].endswith("Ext/Content.xml") for ev in e["evidence"]) for e in content))
        self.assertTrue(edges(g, "hasProcedure", "confirmed"))
        self.assertTrue(any(e["to"] == "object:Document.Заказ" or e["to"] == "object:Catalog.Товары" or "InformationRegister" in e["to"] for e in content))
        self.assertTrue(any(o["kind"] == "outOfScope" for o in g["omissions"]))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_06_selected_xml1_finalize(self):
        g, trace_path = self._http_trace()
        rep = self.tmp / "report-for-finalize"
        proc = run_cli("report", trace_path, "--out-dir", rep)
        self.assertEqual(proc.returncode, 0, proc.stderr[:300])
        ev_text = (rep / "EVIDENCE.md").read_text(encoding="utf-8")
        self.assertIn("ЗарплатаИУправлениеПерсоналомКОРП", ev_text)
        self.assertIn("3.1.30.15", ev_text)
        self.assertIn("Version8_3_24", ev_text)
        self.assertIn("Расширения отсутствуют", ev_text)
        # Build a valid Archify candidate from the scoped trace
        route = next(e for e in edges(g, "handlesRoute", "confirmed") if "GetIBParameters" in (e.get("note") or "") or "GetIBParameters" in e["from"])
        handler_id = route["to"]
        handler_name = handler_id.rsplit(".", 1)[-1]
        components = [
            {"id": "ext", "type": "external", "label": "Внешняя система", "sublabel": "HTTP-клиент"},
            {"id": "svc", "type": "backend", "label": "HTTP-сервис Exchange", "sublabel": "GET /exchange/{Версия}/GetIBParameters"},
            {"id": "handler", "type": "backend", "label": handler_name, "sublabel": "HTTPService.Exchange.Module"},
        ]
        connections = [
            {"id": "c1", "from": "ext", "to": "svc", "label": "GET /exchange/{Версия}/GetIBParameters", "variant": "emphasis"},
            {"id": "c2", "from": "svc", "to": "handler", "label": "handlesRoute"},
        ]
        out_edges = [e for e in g["edges"] if e["from"] == handler_id and e["confidence"] == "confirmed"]
        detail_items = []
        for i, e in enumerate(out_edges[:2]):
            nid = f"t{i}"
            target = e["to"]
            detail_items.append(f"{e['kind']}: {target}")
            ctype = "database" if "Register" in target else "backend"
            components.append({"id": nid, "type": ctype, "label": f"Цель {i+1}", "sublabel": e["kind"]})
            connections.append({"id": f"c{3+i}", "from": "handler", "to": nid, "label": e["kind"]})
        candidate = {
            "schema_version": 1,
            "diagram_type": "architecture",
            "meta": {
                "title": "HTTP-сервис Exchange — xml1",
                "subtitle": "ЗарплатаИУправлениеПерсоналомКОРП 3.1.30.15 · Version8_3_24 · фокус HTTPService.Exchange · глубина 1",
                "locale": "ru",
                "output": "xml1-exchange.html",
                "quality_profile": "showcase",
            },
            "layout": {"mode": "auto"},
            "components": components,
            "connections": connections,
            "cards": [
                {"dot": "cyan", "title": "Контекст и ограничения", "items": [
                    "Конфигурация: ЗарплатаИУправлениеПерсоналомКОРП 3.1.30.15",
                    "Режим совместимости: Version8_3_24",
                    "Расширения отсутствуют — перехватчики расширений не анализировались",
                    "Область анализа: выборочная, фокус HTTPService.Exchange, глубина 1; статический анализ",
                ]},
                {"dot": "emerald", "title": "Доказательства", "items": [
                    "HTTPServices/Exchange.xml: URLTemplate ПараметрыИБ, метод GET, Handler ПолучитьПараметрыИБ_GET",
                    "HTTPServices/Exchange/Ext/Module.bsl: процедура ПолучитьПараметрыИБ_GET",
                ] + detail_items[:4]},
            ],
        }
        cand = self.tmp / "xml1-candidate.json"
        cand.write_text(json.dumps(candidate, ensure_ascii=False), encoding="utf-8")
        html_path = self.tmp / "xml1-exchange.html"
        env = os.environ.copy()
        env["ARCHIFY_UPDATE_CHECK_DISABLED"] = "1"
        env["ARCHIFY_UPDATE_NOTICE_DISABLED"] = "1"
        proc = subprocess.run(
            ["node", str(ARCHIFY), "finalize", "architecture", str(cand), str(html_path),
             "--repo-root", XML1, "--quality", "showcase", "--json"],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=150, env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout[:1500] + proc.stderr[:500])
        payload = None
        for line in proc.stdout.splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("command") == "finalize":
                payload = obj
        self.assertIsNotNone(payload)
        self.assertTrue(payload.get("ok"), payload)
        self.assertEqual(payload["status"], "pass")
        self.assertTrue(html_path.is_file())
        html = html_path.read_text(encoding="utf-8", errors="replace")
        self.assertIn("HTTP-сервис Exchange", html)
        self.assertIn(handler_name, html)
        self.assertIn("Version8_3_24", html)

    def test_99_xml1_unchanged(self):
        after = fmod.snapshot_tree(XML1)
        self.assertEqual(self.snapshot_before, after, "выгрузка xml1 была изменена во время приёмочных тестов")


if __name__ == "__main__":
    unittest.main()
