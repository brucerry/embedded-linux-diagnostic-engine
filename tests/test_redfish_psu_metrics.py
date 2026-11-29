import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_redfish_psu_metrics import decode


class RedfishPsuMetricsTest(unittest.TestCase):
    def test_keeps_input_output_distinct_and_does_not_compute_efficiency(self):
        raw = b'{"@odata.type":"#PowerSupplyMetrics.v1_2_0.PowerSupplyMetrics","Id":"metrics","InputPowerWatts":{"Reading":120.125,"DataSourceUri":"/not-read"},"OutputPowerWatts":{"Reading":0.00}}'
        out = decode(raw, "metrics", hashlib.sha256(raw).hexdigest())
        self.assertEqual(out["input_power"], {"status": "reported", "value_watts": "120.125"})
        self.assertEqual(out["output_power"], {"status": "reported", "value_watts": "0.00"})
        self.assertEqual((out["efficiency"], out["simultaneity"]), ("not_assessed", "not_established"))
        self.assertNotIn("not-read", json.dumps(out))

    def test_cli_requires_exact_file_and_keeps_absent_separate_from_malformed(self):
        script = Path(__file__).resolve().parents[1] / "scripts/check_redfish_psu_metrics.py"
        raw = b'{"@odata.type":"#PowerSupplyMetrics.v1_2_0.PowerSupplyMetrics","Id":"metrics","InputPowerWatts":true,"OutputPowerWatts":null}'
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "psu.json"
            p.write_bytes(raw)
            cmd = [sys.executable, "-B", str(script), "--capture", str(p), "--metrics-id", "metrics",
                   "--expected-sha256", hashlib.sha256(raw).hexdigest()]
            out = json.loads(subprocess.run(cmd, capture_output=True, check=True, timeout=4).stdout)
            self.assertEqual(out["input_power"], {"status": "invalid"})
            self.assertEqual(out["output_power"], {"status": "unavailable"})
            self.assertFalse(out["actions_performed"])
            p.write_bytes(raw + b" ")
            bad = subprocess.run(cmd, capture_output=True, timeout=4)
            self.assertEqual((bad.returncode, bad.stdout), (1, b""))
