import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_powercap_zone_evidence import METRICS, verify


def row(zone, value="0"):
    result = {key: {"status": "unavailable"} for key in METRICS}
    result["energy_microjoules"] = {"status": "observed", "value": value}
    return dict(result, zone=zone, name={"status": "observed", "value": "package"})


class PowercapEvidenceTest(unittest.TestCase):
    def read(self, state, rows, zone="intel-rapl:0", digest=None):
        raw = json.dumps({"schema_version": 1, "powercap": {"status": state, "zones": rows}}).encode()
        return verify(raw, zone, digest or hashlib.sha256(raw).hexdigest())

    def test_selected_zone_preserves_zero_and_never_sums_child(self):
        out = self.read("observed", [row("intel-rapl:0"), row("intel-rapl:0:1", "1499")])
        self.assertEqual(out["observation"]["energy_microjoules"]["value"], "0")
        self.assertEqual(out["observation"]["power_microwatts"], {"status": "unavailable"})
        self.assertEqual(out["power_health"], "not_assessed")

    def test_no_capture_is_not_proof_that_zone_is_missing(self):
        for state in ("unavailable", "truncated", "no_zones"):
            with self.subTest(state=state):
                out = self.read(state, [])
                self.assertEqual(out["status"], "not_returned")
                self.assertIsNone(out["observation"])
                self.assertEqual(out["inventory_status"], state)

    def test_refuses_wrong_digest_duplicates_and_bad_observations(self):
        with self.assertRaises(ValueError):
            self.read("observed", [row("intel-rapl:0")], digest="0" * 64)
        with self.assertRaises(ValueError):
            self.read("observed", [row("intel-rapl:0")] * 2)
        with self.assertRaises(ValueError):
            self.read("no_zones", [row("intel-rapl:0")])
        with self.assertRaises(ValueError):
            self.read("observed", [])
        for value in ("00", "-1", "18446744073709551616", 0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.read("observed", [row("intel-rapl:0", value)])
        with self.assertRaises(ValueError):
            self.read("observed", [row("intel-rapl:0")], zone="intel-rapl:00")

    def test_cli_reads_only_selected_zone_and_rejects_edited_bytes(self):
        script = Path(__file__).resolve().parents[1] / "scripts/check_powercap_zone_evidence.py"
        with tempfile.TemporaryDirectory() as tmp:
            capture = Path(tmp) / "native-inventory.json"
            raw = json.dumps({"schema_version": 1, "powercap": {
                "status": "observed", "zones": [row("intel-rapl:0"), row("intel-rapl:0:1", "777777")],
            }}).encode()
            capture.write_bytes(raw)
            args = [sys.executable, "-B", str(script), "--inventory", str(capture),
                    "--zone", "intel-rapl:0", "--expected-sha256", hashlib.sha256(raw).hexdigest()]
            result = subprocess.run(args, cwd=tmp, check=True, capture_output=True, timeout=5)
            parsed = json.loads(result.stdout)
            self.assertEqual(parsed["observation"]["energy_microjoules"]["value"], "0")
            self.assertFalse(parsed["device_sampled"])
            self.assertNotIn(b"777777", result.stdout)
            capture.write_bytes(raw + b" ")
            result = subprocess.run(args, cwd=tmp, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(result.stdout)
            self.assertIn(b"inventory differs from selected SHA-256", result.stderr)
