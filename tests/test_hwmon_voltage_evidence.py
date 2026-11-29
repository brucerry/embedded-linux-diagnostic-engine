import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_hwmon_voltage_evidence import verify  # noqa: E402


class HwmonVoltageEvidence(unittest.TestCase):
    def setUp(self):
        self.report = {"schema_version": 1, "kind": "hwmon_voltage", "sensor": "hwmon0",
                       "channel": 0, "status": "observed", "unit": "millivolt",
                       "raw_value": "0"}

    def check(self, *, sensor="hwmon0", channel=0, digest=None):
        raw = json.dumps(self.report).encode()
        return verify(raw, sensor, channel, digest or hashlib.sha256(raw).hexdigest())

    def test_signed_channel_zero_and_absence(self):
        for raw in ("0", "-12000", str(-(2**63)), str(2**63 - 1)):
            self.report["raw_value"] = raw
            result = self.check()
            self.assertEqual(result["raw_value"], raw)
            self.assertEqual(result["rail_health"], "not_assessed")
        self.report["status"] = "unavailable"
        with self.assertRaises(ValueError):
            self.check()
        self.report.pop("raw_value")
        self.report.pop("unit")
        self.assertIsNone(self.check()["raw_value"])

    def test_wrong_scope_unit_and_values_rejected(self):
        for arg in ({"sensor": "hwmon1"}, {"channel": 1}, {"channel": True}, {"digest": "0" * 64}):
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                self.check(**arg)
        for raw in (0, "-0", "1.0", "+2", str(-(2**63) - 1), str(2**63)):
            self.report["raw_value"] = raw
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.check()
        self.report["raw_value"] = "0"
        self.report["unit"] = "volt"
        with self.assertRaises(ValueError):
            self.check()
