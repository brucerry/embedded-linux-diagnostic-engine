"""Saved PCI D-state labels cannot claim watts, trusted hardware or a transition."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pci_power_state import verify

BDF = "0000:01:00.0"
BASE = dict(schema_version=1, kind="pci_power_state", device=BDF,
            scope="kernel_reported_d_state_only", power_draw="not_assessed", state_change="none",
            power_state={"status": "observed", "value": "D0"})


def accepted(row):
    raw = json.dumps(row).encode()
    return verify(raw, BDF, hashlib.sha256(raw).hexdigest())


class PowerStateCheck(unittest.TestCase):
    def test_labels_and_absence_remain_distinct(self):
        for value in ("D0", "D1", "D2", "D3hot", "D3cold", "unknown", "error"):
            with self.subTest(value=value):
                row = accepted(dict(BASE, power_state=dict(status="observed", value=value)))
                self.assertEqual((row["status"], row["value"]), ("observed", value))
                self.assertEqual(row["power_draw"], "not_assessed")
                self.assertEqual(row["hardware_identity"], "not_verified")
                self.assertFalse(row["device_sampled"])
        for status in ("unavailable", "inaccessible", "invalid", "changed"):
            with self.subTest(status=status):
                row = accepted(dict(BASE, power_state=dict(status=status)))
                self.assertEqual((row["status"], row["value"]), (status, None))

    def test_rejects_forged_fields_identity_or_state(self):
        for row in (dict(BASE, power_draw=1), dict(BASE, state_change="resumed"),
                    dict(BASE, hardware_identity="verified"), dict(BASE, device="0000:01:00.1"),
                    dict(BASE, schema_version=True), dict(BASE, power_state=None),
                    dict(BASE, power_state=dict(status="observed", value="active")),
                    dict(BASE, power_state=dict(status="observed", value=[])),
                    dict(BASE, power_state=dict(status="changed", value=None))):
            with self.subTest(row=row), self.assertRaises(ValueError):
                accepted(row)
        raw = json.dumps(BASE).encode()
        with self.assertRaises(ValueError):
            verify(raw+b" ", BDF, hashlib.sha256(raw).hexdigest())

    def test_requires_bounds_and_refuses_duplicate_json(self):
        raw = b'{"schema_version":1,"schema_version":1}'
        for candidate in (raw, b"x"*2049):
            with self.subTest(length=len(candidate)), self.assertRaises(ValueError):
                verify(candidate, BDF, hashlib.sha256(candidate).hexdigest())


if __name__ == "__main__":
    unittest.main()
