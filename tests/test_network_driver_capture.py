import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_driver_capture import label, verify


class SavedDriverCapture(unittest.TestCase):
    def test_matches_rust_whitespace_boundary(self):
        self.assertEqual(label(b"x\x1c\0"), {"status": "invalid"})
        self.assertEqual(label(b"\xc2\xa0x\0"), {"status": "observed", "value": "x"})

    def test_checks_report_against_capture_without_public_bus_name(self):
        raw = bytearray(196)
        raw[0] = 3
        raw[4:10] = b"x-test"
        raw[100:109] = b"other-bus"
        raw = bytes(raw)
        report = {"schema_version": 1, "kind": "offline_network_driver_info", "status": "decoded",
                  "device_sampled": False, "driver": {"status": "observed", "value": "x-test"},
                  "driver_version": {"status": "unavailable"}, "firmware_label": {"status": "unavailable"},
                  "pci_bdf": {"status": "not_pcie_bdf"}}
        digest = hashlib.sha256(raw).hexdigest()
        r = verify(raw, json.dumps(report).encode(), digest)
        self.assertTrue(r["decoded_fields_match"])
        self.assertEqual(r["capture_provenance"], "not_verified")
        for field in ("driver", "pci_bdf"):
            bad = {**report, field: {"status": "observed", "value": "other-bus"}}
            with self.assertRaisesRegex(ValueError, "decode differs"):
                verify(raw, json.dumps(bad).encode(), digest)
        with self.assertRaisesRegex(ValueError, "selected bytes"):
            verify(raw, json.dumps(report).encode(), "0"*64)
