import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_usb_link_evidence import valid_device, verify


def record(**patch):
    return {"schema_version": 1, "kind": "usb_device_link", "device": "1-3.2",
            "scope": "kernel_reported_speed_only", "status": "observed",
            "speed_mbps": "1.5", "throughput_measured": False, **patch}


def check(doc):
    raw = json.dumps(doc).encode()
    return verify(raw, "1-3.2", hashlib.sha256(raw).hexdigest())


class UsbLink(unittest.TestCase):
    def test_preserve_fraction_and_withheld_speed(self):
        good = check(record())
        self.assertEqual(good["speed_mbps"], "1.5")
        self.assertFalse(good["throughput_measured"])
        absent = record(status="unavailable")
        del absent["speed_mbps"]
        del absent["throughput_measured"]
        self.assertNotIn("speed_mbps", check(absent))

    def test_reject_changed_selection_and_unbound_or_malformed_value(self):
        for change in ({"device": "1-2"}, {"speed_mbps": 1.5}, {"speed_mbps": "1 MB"},
                       {"speed_mbps": "1\n"}, {"throughput_measured": True},
                       {"status": "unavailable"}, {"schema_version": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(record(**change))
        with self.assertRaises(ValueError):
            verify(json.dumps(record()).encode(), "1-3.2", "0" * 64)
        for selector in ("usb1", "1-0", "1-02", "1-3.2:1.0", "1-65536"):
            self.assertFalse(valid_device(selector))
