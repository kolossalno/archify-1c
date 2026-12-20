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
sys.path.insert(0, str(ROOT / "scripts"))

from archify1c.report import generate_report  # noqa: E402
from archify1c.tracer import build_trace  # noqa: E402


def run_cli(*args, timeout=120):
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(CLI), *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", timeout=timeout,
    )


class TestReport(unittest.TestCase):
    def test_report_files_and_content(self):
        g = build_trace(str(FIX / "base"), depth=10)
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_report(g, tmp)
            for p in paths.values():
                self.assertTrue(Path(p).is_file())
            trace = json.loads(Path(paths["trace"]).read_text(encoding="utf-8"))
            self.assertEqual(trace["edges"], g["edges"])
            ev = Path(paths["evidence"]).read_text(encoding="utf-8")
            for token in ["ТестоваяКонфигурация", "1.0.0.1", "Version8_3_24",
                          "Расширения отсутствуют", "HTTPServices/Exchange.xml",
                          "строки", "статический", "подтверждённых", "OMISSIONS.md"]:
                self.assertIn(token, ev)
            self.assertIn("ЗаписатьВерсиюОбъекта", ev)
            om = Path(paths["omissions"]).read_text(encoding="utf-8")
            for token in ["unsupportedTracing", "Sync", "unresolvedDynamicCall",
                          "routeHandlerNotFound", "отсутствуют", "Выполнить", "WebServices"]:
                self.assertIn(token, om)
            scoped_dir = os.path.join(tmp, "scoped")
            generate_report(build_trace(str(FIX / "base"), focus="HTTPService.Exchange", depth=0), scoped_dir)
            scoped_ev = Path(scoped_dir, "EVIDENCE.md").read_text(encoding="utf-8")
            scoped_om = Path(scoped_dir, "OMISSIONS.md").read_text(encoding="utf-8")
            self.assertIn("выборочная", scoped_ev)
            self.assertIn("outOfScope", scoped_om)
            self.assertIn("scopeLimit", scoped_om)


class TestCli(unittest.TestCase):
    def test_cli_end_to_end_and_determinism(self):
        with tempfile.TemporaryDirectory() as tmp:
            idx = os.path.join(tmp, "index.json")
            tr = os.path.join(tmp, "trace.json")
            rep = os.path.join(tmp, "report")
            r = run_cli("index", FIX / "base", "--out", idx, "--metadata-only")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(json.loads(r.stdout.splitlines()[0])["ok"])
            self.assertTrue(os.path.isfile(idx))
            r = run_cli("check", idx)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertTrue(json.loads(r.stdout.splitlines()[0])["valid"])
            r1 = run_cli("trace", FIX / "base", "--out", tr, "--depth", "10")
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertTrue(json.loads(r1.stdout.splitlines()[0])["schemaValid"])
            r2 = run_cli("trace", FIX / "base", "--out", tr + ".2", "--depth", "10")
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual(Path(tr).read_bytes(), Path(tr + ".2").read_bytes())
            r = run_cli("report", tr, "--out-dir", rep)
            self.assertEqual(r.returncode, 0, r.stderr)
            for name in ("EVIDENCE.md", "OMISSIONS.md", "TRACE.json"):
                self.assertTrue((Path(rep) / name).is_file(), name)
            # performance line present on successful commands
            perf = json.loads(r.stdout.splitlines()[-1])
            self.assertIn("elapsedSeconds", perf["performance"])

    def test_cli_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "x.json")
            r = run_cli("index", FIX / "damaged", "--out", out)
            self.assertEqual(r.returncode, 2)
            err = json.loads(r.stderr.strip().splitlines()[-1])
            self.assertEqual(err["error"], "invalidXml")
            self.assertEqual(err["path"], "Catalogs/Битый.xml")
            r = run_cli("trace", FIX / "base", "--out", out, "--focus", "НетТакогоОбъекта")
            self.assertEqual(r.returncode, 1)
            self.assertEqual(json.loads(r.stderr.strip().splitlines()[-1])["error"], "focusNotFound")
            r = run_cli("index", FIX / "base", "--out", out, "--cache", str(Path(FIX / "base") / "cache_inside"))
            self.assertEqual(r.returncode, 2)
            self.assertEqual(json.loads(r.stderr.strip().splitlines()[-1])["error"], "cacheError")
            # check invalid graph
            g = build_trace(str(FIX / "base"), depth=10)
            g["edges"][0]["evidence"] = []
            if g["edges"][0]["confidence"] != "confirmed":
                for e in g["edges"]:
                    if e["confidence"] == "confirmed":
                        e["evidence"] = []
                        break
            bad = os.path.join(tmp, "bad.json")
            Path(bad).write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
            r = run_cli("check", bad)
            self.assertEqual(r.returncode, 1)
            self.assertFalse(json.loads(r.stdout.splitlines()[0])["valid"])

    def test_cli_bsp_option_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            tr = os.path.join(tmp, "t.json")
            cache = os.path.join(tmp, "cache")
            r = run_cli("trace", FIX / "base", "--out", tr, "--depth", "10", "--bsp-version", "3.0.0", "--cache", cache)
            self.assertEqual(r.returncode, 0, r.stderr)
            g = json.loads(Path(tr).read_text(encoding="utf-8"))
            self.assertTrue(any(o["kind"] == "bspVersionMismatch" for o in g["omissions"]))
            self.assertTrue(os.path.isdir(cache))

    def test_metadata_only_flag_and_focus(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "i.json")
            r = run_cli("index", FIX / "base", "--out", out, "--metadata-only", "--focus", "HTTPService.Exchange")
            self.assertEqual(r.returncode, 0, r.stderr)
            g = json.loads(Path(out).read_text(encoding="utf-8"))
            self.assertEqual(g["configuration"]["analysisScope"]["mode"], "scoped")
            self.assertEqual(len(g["objects"]), 1)
            self.assertEqual(g["procedures"], [])


if __name__ == "__main__":
    unittest.main()
