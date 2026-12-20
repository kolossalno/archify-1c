import hashlib
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class TestStructureAndDocs(unittest.TestCase):
    def test_directory_structure(self):
        for rel in [
            "SKILL.md", "AGENTS.md", "AGENTS.template.md", "NOTICE",
            "references", "scripts/archify1c", "tests", "fixtures", "vendor/archify",
            "examples/http-service-exchange.sequence.json",
        ]:
            self.assertTrue((ROOT / rel).exists(), rel)

    def test_vendor_archify_unmodified_v340(self):
        vendor = ROOT / "vendor" / "archify"
        self.assertTrue((vendor / "LICENSE").is_file())
        self.assertTrue((vendor / "NOTICE").is_file())
        pkg = json.loads((vendor / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["version"], "3.4.0")
        manifest = json.loads((ROOT / "vendor" / "archify-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "3.4.0")
        actual = {}
        for p in vendor.rglob("*"):
            if p.is_file():
                rel = p.relative_to(vendor).as_posix()
                actual[rel] = sha256(p)
        self.assertEqual(set(actual), set(manifest["files"]), "vendor/archify file set changed")
        for rel, digest in manifest["files"].items():
            self.assertEqual(actual[rel], digest, f"vendor/archify/{rel} modified")
        try:
            res = subprocess.run(
                ["node", str(vendor / "bin" / "archify.mjs"), "guide", "--draft", "architecture"],
                capture_output=True, text=True, encoding="utf-8", timeout=60,
            )
        except FileNotFoundError:
            self.skipTest("node is not installed")
        self.assertEqual(res.returncode, 0, res.stderr[:500])

    def test_sources_versions_and_notice(self):
        text = (ROOT / "references" / "sources-and-versions.md").read_text(encoding="utf-8")
        for token in [
            "https://github.com/tt-a1i/archify", "https://github.com/Nikolay-Shirokov/cc-1c-skills",
            "https://github.com/brake71/1c-ssl-skills", "3.4.0", "3.1.11",
            "fdca69ddb12499a0f1c9264f1857a8410bf3df49",
            "69a6715f99f09f06aa7d29c17f184c806a408d79",
            "fa76295744b7ad17bd3e0d9f504a8e473bf21a33",
            "Apache-2.0", "MIT",
        ]:
            self.assertIn(token, text)
        for notice in [ROOT / "NOTICE", ROOT.parent / "NOTICE"]:
            self.assertTrue(notice.is_file(), str(notice))
            nt = notice.read_text(encoding="utf-8")
            for token in ["Archify", "Apache-2.0", "cc-1c-skills", "1c-ssl-skills", "MIT", "3.1.11"]:
                self.assertIn(token, nt)

    def test_skill_paths_exist_and_references_linked(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        skill_inline = re.sub(r"```.*?```", "", skill, flags=re.S)
        tokens = set(re.findall(r"`([^`]+)`", skill_inline))
        checked = 0
        for token in tokens:
            if token.startswith(("references/", "scripts/", "vendor/", "examples/")):
                path = ROOT / token.rstrip(".,;")
                self.assertTrue(path.exists(), f"missing path in SKILL.md: {token}")
                checked += 1
        self.assertGreaterEqual(checked, 10)
        refs = sorted(p.name for p in (ROOT / "references").glob("*.md"))
        for name in refs:
            self.assertIn(f"references/{name}", skill, f"{name} not linked from SKILL.md")
        for cmd in ["`index", "`trace", "`report", "`check", "finalize"]:
            self.assertIn(cmd, skill)

    def test_agents_and_template_mandatory_checks(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        template = (ROOT / "AGENTS.template.md").read_text(encoding="utf-8")
        mandatory = [
            "EventSubscriptions", "RegisterRecords", "HTTP-сервисы", "регламентные задания",
            "планы обмена", "БСП", "перехватчики", "omissions", "Выполнить", "Вычислить",
            "WebServices", "только для чтения", "фокус", "archify finalize",
        ]
        for token in mandatory:
            self.assertIn(token, agents, f"AGENTS.md missing {token}")
        for token in mandatory[:-2]:
            self.assertIn(token, template, f"AGENTS.template.md missing {token}")
        self.assertIn(r"C:\1CProj\arhify\xml1", agents)
        self.assertIn("не анализировались", agents)
        self.assertIn("не анализировались", template)

    def test_bsp_version_and_limits_consistent(self):
        bsp = (ROOT / "references" / "bsp-conventions.md").read_text(encoding="utf-8")
        limits = (ROOT / "references" / "analysis-limits.md").read_text(encoding="utf-8")
        self.assertIn("3.1.11", bsp)
        self.assertIn("bspVersionMismatch", bsp)
        self.assertIn("bspVersionMismatch", limits)
        self.assertIn("analysis-limits.md", (ROOT / "SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("analysis-limits.md", (ROOT / "AGENTS.template.md").read_text(encoding="utf-8"))

    def test_recipes_reference_existing_archify_types_and_fields(self):
        recipes = (ROOT / "references" / "diagram-recipes.md").read_text(encoding="utf-8")
        sections = re.split(r"(?m)^## ", recipes)
        numbered = [s for s in sections if re.match(r"\d+\.\s", s)]
        self.assertGreaterEqual(len(numbered), 7)
        schemas_dir = ROOT / "vendor" / "archify" / "schemas"
        for sec in numbered:
            self.assertIn("**Тип:**", sec, sec[:60])
            self.assertIn("Обязательные поля", sec, sec[:60])
            m = re.search(r"\*\*Тип:\*\*[^\n]*?`(architecture|sequence|dataflow|workflow|lifecycle|erd|class|tree|timeline|waterfall)`", sec)
            if not m:
                m = re.search(r"\*\*Тип:\*\*.*?\b(architecture|sequence|dataflow|workflow|lifecycle|erd|class|tree|timeline|waterfall)\b", sec)
            self.assertIsNotNone(m, sec[:80])
            dtype = m.group(1)
            self.assertTrue((schemas_dir / f"{dtype}.schema.json").is_file(), dtype)


if __name__ == "__main__":
    unittest.main()
