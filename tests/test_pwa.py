"""Checks for the ASHA-facing PWA in pwa/.

Static checks always run. JavaScript unit tests run when Node.js is installed.
The real-browser test (installability, service worker, offline reload, persistence,
language switching) is opt-in because it launches Chrome/Edge:
    set SAKHISETU_PWA_E2E=1
"""

import json
import os
import re
import shutil
import struct
import subprocess
import unittest
from pathlib import Path

PWA = Path(__file__).resolve().parent.parent / "pwa"
LANGS = ["en", "hi", "kn", "te", "ta"]


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
    return struct.unpack(">II", data[16:24])


class PwaStaticTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((PWA / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.sw = (PWA / "sw.js").read_text(encoding="utf-8")
        self.index = (PWA / "index.html").read_text(encoding="utf-8")

    def test_manifest_is_installable(self):
        m = self.manifest
        self.assertEqual(m["display"], "standalone")
        for key in ("name", "short_name", "start_url", "scope", "theme_color", "background_color"):
            self.assertTrue(m.get(key), key)
        sizes = {(i["sizes"], i["purpose"]) for i in m["icons"]}
        self.assertIn(("192x192", "any"), sizes)
        self.assertIn(("512x512", "any"), sizes)
        self.assertIn(("512x512", "maskable"), sizes)
        for icon in m["icons"]:
            path = PWA / icon["src"]
            self.assertTrue(path.is_file(), icon["src"])
            if icon["src"].endswith(".png"):
                side = int(icon["sizes"].split("x")[0])
                self.assertEqual(_png_size(path), (side, side), icon["src"])

    def test_index_links_manifest_viewport_and_module(self):
        self.assertIn('rel="manifest"', self.index)
        self.assertIn("width=device-width", self.index)
        self.assertIn('type="module" src="js/app.js"', self.index)
        self.assertRegex(self.index, r'<html lang="[a-z]{2}"')

    def test_service_worker_precaches_every_runtime_file(self):
        listed = set(re.findall(r'^\s+"([^"]+)",?$', self.sw.split("const SHELL = [")[1].split("];")[0], re.M))
        for entry in listed:
            if entry != "./":
                self.assertTrue((PWA / entry).is_file(), f"precache entry missing on disk: {entry}")
        runtime = [
            p.relative_to(PWA).as_posix()
            for folder in ("js", "css", "locales", "icons")
            for p in (PWA / folder).iterdir()
            if p.is_file()
        ] + ["index.html", "manifest.webmanifest"]
        self.assertEqual(sorted(set(runtime) - listed), [], "runtime files not precached")

    def test_service_worker_uses_versioned_cache_and_does_not_cache_records(self):
        self.assertRegex(self.sw, r'CACHE_VERSION = "sakhisetu-shell-v\d+"')
        self.assertIn("caches.delete", self.sw)
        self.assertNotIn("indexedDB", self.sw)

    def test_no_external_network_resources(self):
        for path in list(PWA.rglob("*.js")) + list(PWA.rglob("*.css")) + [PWA / "index.html"]:
            if "tests" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r'(src|href)="https?://', path.name)
            self.assertNotRegex(text, r"url\(\s*['\"]?https?://", path.name)
            self.assertNotIn("fetch(\"http", text, path.name)

    def test_five_languages_with_identical_keys(self):
        dicts = {c: json.loads((PWA / "locales" / f"{c}.json").read_text(encoding="utf-8")) for c in LANGS}
        for code in LANGS[1:]:
            self.assertEqual(set(dicts[code]), set(dicts["en"]), code)
            self.assertTrue(all(v.strip() for v in dicts[code].values()), code)

    def test_app_code_never_claims_a_prediction(self):
        risk = (PWA / "js" / "risk.js").read_text(encoding="utf-8")
        self.assertIn("available: false", risk)
        self.assertIn("prediction: null", risk)

    def test_streamlit_dashboard_untouched_by_pwa(self):
        self.assertTrue((PWA.parent / "dashboard" / "app.py").is_file())


@unittest.skipIf(shutil.which("node") is None, "Node.js not installed")
class PwaNodeTests(unittest.TestCase):
    def test_javascript_unit_tests(self):
        result = subprocess.run(
            ["node", "--test", str(PWA / "tests" / "unit.test.mjs")],
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(os.environ.get("SAKHISETU_PWA_E2E") == "1", "set SAKHISETU_PWA_E2E=1 to run the browser test")
    def test_browser_end_to_end(self):
        result = subprocess.run(
            ["node", str(PWA / "tests" / "e2e.mjs")], capture_output=True, text=True, timeout=240
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("SKIP", result.stdout, "no browser available")


if __name__ == "__main__":
    unittest.main()
