import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "archify1c.py"
FIX = ROOT / "fixtures"
ARCHIFY = ROOT / "vendor" / "archify" / "bin" / "archify.mjs"
sys.path.insert(0, str(ROOT / "scripts"))

from archify1c.report import generate_report  # noqa: E402
from archify1c.tracer import build_trace  # noqa: E402


def run_cli(*args, timeout=120):
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(CLI), *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", timeout=timeout,
    )


def run_finalize(candidate: Path, out_html: Path, repo_root: Path, timeout=120):
    env = os.environ.copy()
    env["ARCHIFY_UPDATE_CHECK_DISABLED"] = "1"
    env["ARCHIFY_UPDATE_NOTICE_DISABLED"] = "1"
    return subprocess.run(
        ["node", str(ARCHIFY), "finalize", "architecture", str(candidate), str(out_html),
         "--repo-root", str(repo_root), "--quality", "showcase", "--json"],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=timeout, env=env,
    )


def make_integration_candidate() -> dict:
    return {
        "schema_version": 1,
        "diagram_type": "architecture",
        "meta": {
            "title": "Интеграционный сценарий 1С",
            "subtitle": "ТестоваяКонфигурация 1.0.0.1 · Version8_3_24 · статический анализ",
            "locale": "ru",
            "output": "integration.html",
            "quality_profile": "showcase",
        },
        "layout": {"mode": "auto"},
        "components": [
            {"id": "ext", "type": "external", "label": "Внешняя система", "sublabel": "HTTP-клиент"},
            {"id": "http", "type": "backend", "label": "HTTP-сервис Exchange", "sublabel": "GET /exchange/{Версия}/GetIBParameters"},
            {"id": "handler", "type": "backend", "label": "ПолучитьПараметрыИБ_GET", "sublabel": "HTTPService.Exchange.Module"},
            {"id": "service", "type": "backend", "label": "ОбработатьЗаказ", "sublabel": "CommonModule.ЗаказыСервер"},
            {"id": "rates", "type": "database", "label": "КурсыВалют", "sublabel": "Регистр сведений"},
            {"id": "doc", "type": "backend", "label": "Документ Заказ", "sublabel": "RegisterRecords"},
            {"id": "stock", "type": "database", "label": "ТоварыНаСкладах", "sublabel": "Регистр накопления"},
            {"id": "sub", "type": "backend", "label": "Подписка ЗаписатьВерсиюОбъекта", "sublabel": "EventSubscription"},
            {"id": "subhandler", "type": "backend", "label": "Обработчик ЗаписатьВерсиюОбъекта", "sublabel": "CommonModule.ВерсионированиеОбъектовСобытия"},
        ],
        "connections": [
            {"id": "c1", "from": "ext", "to": "http", "label": "GET /exchange/{Версия}/GetIBParameters", "variant": "emphasis"},
            {"id": "c2", "from": "http", "to": "handler", "label": "handlesRoute"},
            {"id": "c3", "from": "handler", "to": "service", "label": "calls"},
            {"id": "c4", "from": "service", "to": "rates", "label": "writes"},
            {"id": "c5", "from": "doc", "to": "stock", "label": "writes: RegisterRecords (неявно)", "variant": "emphasis"},
            {"id": "c6", "from": "sub", "to": "subhandler", "label": "subscribes"},
        ],
        "cards": [
            {"dot": "cyan", "title": "Контекст", "items": [
                "ТестоваяКонфигурация 1.0.0.1, режим совместимости Version8_3_24",
                "Расширения отсутствуют — перехватчики расширений не анализировались",
                "Статический анализ; неподтверждённые связи перечислены в OMISSIONS.md",
            ]},
            {"dot": "emerald", "title": "Источники", "items": [
                "HTTPServices/Exchange.xml и HTTPServices/Exchange/Ext/Module.bsl",
                "Documents/Заказ.xml: RegisterRecords → AccumulationRegister.ТоварыНаСкладах",
                "EventSubscriptions/ЗаписатьВерсиюОбъекта.xml → CommonModule.ВерсионированиеОбъектовСобытия",
            ]},
        ],
    }


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class FinalizeIntegrationTests(unittest.TestCase):
    def test_example_candidate_passes_finalize(self):
        with tempfile.TemporaryDirectory() as tmp:
            cand = Path(tmp) / "candidate.json"
            shutil.copyfile(ROOT / "examples" / "http-service-exchange.architecture.json", cand)
            out = Path(tmp) / "diagram.html"
            proc = run_finalize(cand, out, FIX / "base")
            self.assertEqual(proc.returncode, 0, proc.stdout[:1000] + proc.stderr[:500])
            lines = [l for l in proc.stdout.splitlines() if l.strip()]
            payload = None
            for line in lines:
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict) and obj.get("command") == "finalize":
                    payload = obj
            self.assertIsNotNone(payload)
            self.assertTrue(payload.get("ok"), payload)
            self.assertEqual(payload["status"], "pass")
            self.assertEqual(payload["gates"]["validate"], "pass")
            self.assertEqual(payload["gates"]["deliver"], "pass")
            self.assertEqual(payload["gates"]["check"], "pass")
            self.assertTrue(out.is_file())
            html = out.read_text(encoding="utf-8", errors="replace")
            self.assertGreater(len(html), 100_000)
            self.assertIn("HTTP-сервис Exchange", html)
            self.assertIn("HTTPServices/Exchange.xml", html)
            # standalone/offline: no external script or stylesheet resources
            import re
            self.assertEqual(re.findall(r'<script[^>]+src=["\']https?://', html), [])
            self.assertEqual(re.findall(r'<link[^>]+href=["\']https?://', html), [])

    def test_invalid_candidate_fails_finalize(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = {
                "schema_version": 1,
                "diagram_type": "architecture",
                "meta": {"title": "Bad", "locale": "ru", "output": "bad.html", "quality_profile": "showcase"},
                "layout": {"mode": "auto"},
                "components": [],
                "connections": [],
            }
            cand = Path(tmp) / "bad.json"
            cand.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
            out = Path(tmp) / "bad.html"
            proc = run_finalize(cand, out, FIX / "base")
            self.assertNotEqual(proc.returncode, 0)
            payload = None
            for line in proc.stdout.splitlines():
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict) and obj.get("command") == "finalize":
                    payload = obj
            self.assertIsNotNone(payload)
            self.assertFalse(payload.get("ok"))
            self.assertNotEqual(payload.get("status"), "pass")
            self.assertFalse(out.exists() and out.stat().st_size > 0)

    def test_trace_report_candidate_finalize_on_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            tr = Path(tmp) / "trace.json"
            r = run_cli("trace", FIX / "base", "--out", tr, "--depth", "10")
            self.assertEqual(r.returncode, 0, r.stderr)
            graph = json.loads(tr.read_text(encoding="utf-8"))
            # scenario graph covers HTTP route, subscription, metadata register movement or omissions
            kinds = {e["kind"] for e in graph["edges"]}
            self.assertTrue({"handlesRoute", "subscribes", "writes"} <= kinds)
            rep = Path(tmp) / "report"
            r = run_cli("report", tr, "--out-dir", rep)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("HTTPServices/Exchange.xml", (rep / "EVIDENCE.md").read_text(encoding="utf-8"))
            self.assertIn("unsupportedTracing", (rep / "OMISSIONS.md").read_text(encoding="utf-8"))
            cand = Path(tmp) / "candidate.json"
            cand.write_text(json.dumps(make_integration_candidate(), ensure_ascii=False), encoding="utf-8")
            out = Path(tmp) / "diagram.html"
            proc = run_finalize(cand, out, FIX / "base")
            self.assertEqual(proc.returncode, 0, proc.stdout[:1500] + proc.stderr[:500])
            html = out.read_text(encoding="utf-8", errors="replace")
            for label in ["HTTP-сервис Exchange", "GET /exchange/{Версия}/GetIBParameters",
                          "RegisterRecords", "ЗаписатьВерсиюОбъекта", "ТоварыНаСкладах"]:
                self.assertIn(label, html, label)
            self.assertIn("Расширения отсутствуют", html)


if __name__ == "__main__":
    unittest.main()
