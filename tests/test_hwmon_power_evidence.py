import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_hwmon_power_evidence import verify


class PowerEvidenceTest(unittest.TestCase):
    def report(self, **fields):
        doc = dict(schema_version=1, kind="hwmon_power", sensor="hwmon0", channel=1) | fields
        return json.dumps(doc).encode()

    def parse(self, raw):
        return verify(raw, "hwmon0", 1, hashlib.sha256(raw).hexdigest())

    def test_zero_signed_and_unavailable(self):
        for value in ("0", "-410", "9223372036854775807"):
            self.assertEqual(self.parse(self.report(status="observed", unit="microwatt",
                                                   raw_value=value))["raw_value"], value)
        self.assertIsNone(self.parse(self.report(status="unavailable"))["raw_value"])

    def test_bad_value_unit_or_claim(self):
        for value, unit in (("-0", "microwatt"), ("9223372036854775808", "microwatt"), ("1", "watt")):
            with self.assertRaises(ValueError):
                self.parse(self.report(status="observed", raw_value=value, unit=unit))
        with self.assertRaises(ValueError):
            self.parse(self.report(status="invalid", raw_value="10", unit="microwatt"))

    def test_other_sensor_or_digest(self):
        raw = self.report(status="unavailable")
        with self.assertRaises(ValueError):
            verify(raw, "hwmon0", 2, hashlib.sha256(raw).hexdigest())
        with self.assertRaises(ValueError):
            verify(raw, "hwmon0", 1, "0"*64)
