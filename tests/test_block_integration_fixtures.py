"""Maintain the cross-project synthetic storage evidence contract via the real CLI."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unittest

TESTS = Path(__file__).resolve().parent
SAMPLES = TESTS / "fixtures" / "block-io"
SCRIPT = TESTS.parent / "scripts" / "compare_block_stats_evidence.py"


class IntegrationFixtures(unittest.TestCase):
    def test_pinned_samples_through_cli(self):
        m = json.loads((SAMPLES / "manifest.json").read_bytes())
        self.assertIs(m["hardware_observed"], False)
        pins = m["expected_sha256"]
        self.assertEqual(set(pins) | {"manifest.json"}, {p.name for p in SAMPLES.iterdir()})
        for name, pin in pins.items():
            self.assertEqual(sha256((SAMPLES / name).read_bytes()).hexdigest(), pin)
        self.assertEqual(len(m["cases"]), 4)
        for case in m["cases"]:
            with self.subTest(case=case["outcome"]):
                args = [sys.executable, "-B", str(SCRIPT), "--device", m["device"]]
                for key in ("before", "after"):
                    report, receipt = (case[key] + ext for ext in (".report.json", ".receipt.json"))
                    args += ["--" + key, str(SAMPLES / report), pins[report],
                             str(SAMPLES / receipt), pins[receipt]]
                p = subprocess.run(args, capture_output=True, text=True, timeout=5)
                if case["outcome"].startswith("refused_"):
                    self.assertEqual((p.returncode, p.stdout), (1, ""))
                    pattern = {"refused_different_attachment": "differ in target, boot, or attachment",
                               "refused_reverse_time": "capture time must increase"}[case["outcome"]]
                    self.assertIn(pattern, p.stderr)
                else:
                    self.assertEqual(p.returncode, 0, p.stderr)
                    expected = json.loads((SAMPLES / (case["after"] + ".expected.json")).read_bytes())
                    self.assertEqual(json.loads(p.stdout), expected)
