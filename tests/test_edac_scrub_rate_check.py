"""The verifier preserves legacy EDAC rate states and limits."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_edac_scrub_rate import verify

BASE = dict(schema_version=1, kind="edac_scrub_rate", controller="mc0",
            scope="legacy_controller_attribute_only", unit="bytes_per_second",
            scrub_coverage="not_assessed", state_change="none",
            rate={"status": "observed", "value": "0"})


def checked(row):
    raw = json.dumps(row).encode()
    return verify(raw, "mc0", hashlib.sha256(raw).hexdigest())


class EdacScrubRateCheck(unittest.TestCase):
    def test_distinct_values_and_unavailable(self):
        for val in ("0", "18446744073709551615"):
            row = checked(dict(BASE, rate={"status": "observed", "value": val}))
            self.assertEqual((row["status"], row["value"]), ("observed", val))
            self.assertFalse(row["device_sampled"])
        for status in ("unavailable", "changed", "kernel_reports_unavailable"):
            row = checked(dict(BASE, rate={"status": status}))
            self.assertEqual((row["status"], row["value"]), (status, None))

    def test_rejects_other_controller_coverage_and_bad_numbers(self):
        invalid = [dict(BASE, controller="mc1"), dict(BASE, scrub_coverage="passed"),
                   dict(BASE, unit="cycles"), dict(BASE, schema_version=True),
                   dict(BASE, rate={"status": "unavailable", "value": None})]
        invalid.extend(dict(BASE, rate={"status": "observed", "value": v})
                       for v in ["00", "-1", "18446744073709551616", 0, "1.5"])
        for row in invalid:
            with self.subTest(row=row), self.assertRaises(ValueError):
                checked(row)
        raw = json.dumps(BASE).encode()
        with self.assertRaises(ValueError):
            verify(raw + b" ", "mc0", hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    unittest.main()
