"""Bound the controller interpretation of selected SATA reports."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_sata_link_evidence import valid_link, verify  # noqa: E402


class SataLinkEvidence(unittest.TestCase):
    def setUp(self):
        self.report = {"schema_version": 1, "kind": "sata_link_speed",
                       "link": "link1.0", "scope": "libata_sysfs_attributes_only",
                       "status": "observed", "throughput_measured": False,
                       "negotiated": {"status": "observed", "gbps": "6.0"},
                       "software_limit": {"status": "unavailable"},
                       "hardware_limit": {"status": "unavailable"}}

    def check(self, link="link1.0", digest=None):
        data = json.dumps(self.report).encode()
        return verify(data, link, digest or hashlib.sha256(data).hexdigest())

    def test_keeps_both_unknown_limits_with_negotiated_speed(self):
        result = self.check()
        self.assertEqual(result["observations"], {k: self.report[k] for k in
                         ("negotiated", "software_limit", "hardware_limit")})
        self.assertEqual(result["drive_health"], "not_assessed")
        self.assertIs(result["throughput_measured"], False)
        with self.assertRaisesRegex(ValueError, "scope or link"):
            self.check(link="link1")
        with self.assertRaisesRegex(ValueError, "differs"):
            self.check(digest="0" * 64)

    def test_rejects_invalid_and_fabricated_values(self):
        for speed in ("0", 6, "6000", True, None):
            self.report["negotiated"]["gbps"] = speed
            with self.subTest(speed=speed), self.assertRaises(ValueError):
                self.check()
        for bad in ("link01", "link1.00", "../link1", "link4294967296", "link1\n"):
            self.assertFalse(valid_link(bad))
        self.assertTrue(valid_link("link4294967295.4294967295"))

    def test_unavailable_device_cannot_carry_measurements(self):
        self.report["status"] = "changed"
        with self.assertRaises(ValueError):
            self.check()
        for key in ("negotiated", "software_limit", "hardware_limit", "throughput_measured"):
            self.report.pop(key)
        self.assertEqual(self.check()["observations"], {})
