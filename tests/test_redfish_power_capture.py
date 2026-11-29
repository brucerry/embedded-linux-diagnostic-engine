import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_redfish_power_capture import decode


def sample(**values):
    return json.dumps({"@odata.type": "#Sensor.v1_11_0.Sensor", "Id": "psu1",
                       "ReadingType": "Power", "ReadingUnits": "W", "Reading": 0,
                       **values}).encode()


class RedfishPowerTest(unittest.TestCase):
    def test_signed_watts_and_missing_preserve_states(self):
        for value, text in ((0, "0"), (-0.625, "-0.625"), (512.125, "512.125")):
            row = decode(sample(Reading=value), "psu1")
            self.assertEqual(row["reading"], {"status": "reported", "value_watts": text})
            self.assertEqual(row["power_health"], "not_assessed")
        for raw, status in ((sample(ReadingUnits="kW"), "unsupported_type_or_unit"),
                            (sample(ReadingType="EnergyWh"), "unsupported_type_or_unit"),
                            (sample(Reading=None), "unavailable"), (sample(Reading=True), "invalid")):
            self.assertEqual(decode(raw, "psu1")["reading"], {"status": status})

    def test_cli_exact_digest_and_privacy(self):
        script = Path(__file__).resolve().parents[1] / "scripts/check_redfish_power_capture.py"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sensor.json"
            raw = sample(Reading=1.125, Oem={"unknown": "synthetic-private"}, Actions={"#reset": {}})
            path.write_bytes(raw)
            call = [sys.executable, "-B", str(script), "--capture", str(path), "--sensor-id", "psu1",
                    "--expected-sha256", hashlib.sha256(raw).hexdigest()]
            p = subprocess.run(call, cwd=tmp, capture_output=True, check=True, timeout=5)
            self.assertNotIn(b"synthetic-private", p.stdout)
            self.assertNotIn(b"#reset", p.stdout)
            self.assertFalse(json.loads(p.stdout)["actions_performed"])
            path.write_bytes(raw + b" ")
            denied = subprocess.run(call, cwd=tmp, capture_output=True, timeout=5)
            self.assertEqual((denied.returncode, denied.stdout), (1, b""))
