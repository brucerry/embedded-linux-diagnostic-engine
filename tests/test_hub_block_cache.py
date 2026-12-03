import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "plan_hub_block_cache.py"
FIXTURE = ROOT / "tests" / "fixtures" / "block-cache"
PIN = json.loads((FIXTURE / "fixture-manifest.json").read_text())
CAPS = FIXTURE / "capabilities.json"
EXPECTED = FIXTURE / "eldsample.json"
MISSING = FIXTURE / "eldmissing.json"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def run(device, *extra, capabilities=CAPS, cap_digest=None):
    if cap_digest is None:
        cap_digest = PIN["fixtures"]["capabilities.json"]
    return subprocess.run([sys.executable, "-B", str(SCRIPT), "--device", device,
                           "--capabilities", str(capabilities), "--capabilities-sha256", cap_digest,
                           *extra], capture_output=True, check=False, timeout=4)


def pair(path, digest_value=None):
    if digest_value is None:
        digest_value = PIN["fixtures"][path.name]
    return ("--report", str(path), "--report-sha256", digest_value)


class TestBlockCacheHandoff(unittest.TestCase):
    def refused(self, run_result):
        self.assertNotEqual(run_result.returncode, 0)
        self.assertEqual(run_result.stdout, b"")

    def test_exact_fixture_preflight_and_preview(self):
        for name, expected in PIN["fixtures"].items():
            self.assertEqual(digest((FIXTURE / name).read_bytes()), expected)
        proc = run("eldsample")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["argvPreview"], ["storage", "block-cache", "--device", "eldsample"])
        self.assertIs(result["canExecute"], False)
        self.assertIs(result["hostSampled"], False)
        self.assertNotIn("evidence", result)

    def test_reports_keep_false_distinct_from_missing(self):
        for device, file, expected in (
            ("eldsample", EXPECTED, {"status": "observed", "write_cache":
             {"status": "observed", "value": "write_back"}, "fua": {"status": "observed", "value": False}}),
            ("eldmissing", MISSING, {"status": "unavailable"}),
        ):
            with self.subTest(device=device):
                proc = run(device, *pair(file))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                result = json.loads(proc.stdout)
                self.assertEqual(result["evidence"], expected)
                self.assertIs(result["durabilityTested"], False)
                self.assertIs(result["deviceOpened"], False)
                self.assertIs(result["canExecute"], False)
                self.assertEqual(result["reportSHA256"], PIN["fixtures"][file.name])

    def test_wrong_device_flags_and_digests_refused(self):
        for bad in ("../loop0", "loop0/queue", "-loop0", "Dísk0", "x" * 33):
            with self.subTest(bad=bad):
                self.refused(run(bad))
        self.refused(run("eldmissing", *pair(EXPECTED)))
        self.refused(run("eldsample", "--run"))
        self.refused(run("eldsample", cap_digest="0" * 64))
        self.refused(run("eldsample", "--report", str(EXPECTED)))
        self.refused(run("eldsample", *pair(EXPECTED, "0" * 64)))

    def test_wrong_semantics_even_with_valid_digest_refused(self):
        data = EXPECTED.read_bytes()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "report.json"
            controls = {
                b'"fua":{"status":"observed","value":false}': (
                    b'"fua":{"status":"observed","value":0}',
                    b'"fua":{"status":"unavailable","value":false}'),
                b'"durability_tested":false': (b'"durability_tested":true',),
                b'"device_opened":false': (b'"device_opened":true',),
                b'"schema_version":1': (b'"schema_version":true', b'"schema_version":1,"schema_version":1'),
            }
            for pattern, replacements in controls.items():
                self.assertIn(pattern, data)
                for changed in replacements:
                    with self.subTest(changed=changed):
                        raw = data.replace(pattern, changed, 1)
                        p.write_bytes(raw)
                        self.refused(run("eldsample", *pair(p, digest(raw))))
            p.unlink()
            p.symlink_to(EXPECTED)
            self.refused(run("eldsample", *pair(p, PIN["fixtures"][EXPECTED.name])))


if __name__ == "__main__":
    unittest.main()
