import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from import_block_window_evidence import load_receipt
from test_block_window_evidence import view
from test_block_window_plan import capability


class TestBlockWindowImport(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.caps = Path(directory.name) / "caps.json"
        self.report = Path(directory.name) / "report.json"
        self.caps_sha = self.write(self.caps, capability())

    def write(self, path, value):
        raw = json.dumps(value).encode()
        path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def test_import_records_independent_pins_without_claiming_provenance(self):
        sha = self.write(self.report, view())
        result = load_receipt(self.caps, self.caps_sha, self.report, sha, "sda", 250)
        self.assertEqual(result["inputs"], {"capabilities_sha256": self.caps_sha,
                                             "report_sha256": sha})
        self.assertEqual(result["selection"]["device"], "sda")
        self.assertEqual(result["source_authentication"], "not_verified")
        self.assertEqual(result["execution"], "none")
        self.assertEqual(result["observation"]["reported_counter_fields"], 11)
        self.assertFalse(result["observation"]["throughput_measured"])

    def test_refusal_never_gets_a_field_count(self):
        data = view()
        for key in ("continuity", "sample_start_interval_ms", "counters"):
            data.pop(key)
        sha = self.write(self.report, dict(data, status="not_comparable",
                                          reason="diskseq_unavailable"))
        result = load_receipt(self.caps, self.caps_sha, self.report, sha, "sda", 250)
        self.assertEqual(result["observation"]["reason"], "diskseq_unavailable")
        self.assertNotIn("reported_counter_fields", result["observation"])

    def test_wrong_pins_or_selection_produce_no_receipt(self):
        sha = self.write(self.report, view())
        for args in ((None, sha, "sda", 250), (self.caps_sha, None, "sda", 250),
                     ("0"*64, sha, "sda", 250), (self.caps_sha, "0"*64, "sda", 250),
                     (self.caps_sha, sha, "sdb", 250), (self.caps_sha, sha, "sda", 500)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                load_receipt(self.caps, args[0], self.report, *args[1:])

    def test_cli_prints_only_verified_receipt(self):
        cmd = [sys.executable, "-B", str(ROOT / "scripts/import_block_window_evidence.py"),
               "--capabilities", str(self.caps), "--capabilities-sha256", self.caps_sha,
               "--report", str(self.report), "--device", "sda", "--sample-ms", "250",
               "--report-sha256"]
        sha = self.write(self.report, view())
        good = subprocess.run(cmd + [sha], capture_output=True, text=True, timeout=5)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)["kind"], "block_window_import_receipt")
        bad = subprocess.run(cmd + ["0"*64], capture_output=True, text=True, timeout=5)
        self.assertEqual((bad.returncode, bad.stdout), (1, ""))

    def test_cross_consumer_golden_fixtures(self):
        files = ROOT / "tests/fixtures/block-window-import"
        for label in ("observed", "not-comparable"):
            with self.subTest(label=label):
                expected = json.loads((files / (label + "-receipt.json")).read_text())
                result = load_receipt(files / "capabilities.json",
                                      expected["inputs"]["capabilities_sha256"],
                                      files / (label + "-report.json"),
                                      expected["inputs"]["report_sha256"], "sda", 250)
                self.assertEqual(result, expected)
