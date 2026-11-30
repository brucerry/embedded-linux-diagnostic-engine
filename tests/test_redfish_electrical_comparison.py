import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from compare_redfish_electrical import compare


def capture(number, sensor="fixture-rail", unit="A"):
    return (f'{{"@odata.type":"#Sensor.v1_11_0.Sensor","Id":"{sensor}",'
            f'"ReadingType":"Current","ReadingUnits":"{unit}","Reading":{number}}}').encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def compare_current(a, b):
    return compare(a, b, before_sha256=sha(a), after_sha256=sha(b),
                   sensor_id="fixture-rail", quantity="current")


class Compare(unittest.TestCase):
    def test_decimal_difference_and_zero_are_exact(self):
        selected = compare_current(capture("-0.000000000001"), capture("0"))
        self.assertEqual(selected["result"], {"status": "compared", "delta": {
            "value": "0.000000000001", "unit": "A",
        }})
        self.assertEqual(selected["after"]["reading"], {
            "status": "reported", "value_amperes": "0",
        })
        self.assertEqual(selected["same_physical_sensor"], "not_verified")
        self.assertFalse(selected["actions_performed"])

    def test_missing_or_unsupported_is_not_zero(self):
        for raw, status in ((capture("null"), "unavailable"),
                            (capture("25", unit="mA"), "unsupported_type_or_unit"),
                            (capture("false"), "invalid")):
            with self.subTest(status=status):
                out = compare_current(capture("0"), raw)
                self.assertEqual(out["result"]["status"], "not_comparable")
                self.assertNotIn("delta", out["result"])
                self.assertEqual(out["after"]["reading"], {"status": status})

    def test_wrong_sensor_refused(self):
        with self.assertRaisesRegex(ValueError, "selected sensor ID"):
            compare_current(capture("0"), capture("0", sensor="different-rail"))

    def test_cli_from_outside_checkout_and_wrong_digest(self):
        a, b = capture("-0.6250"), capture("0.1250")
        with tempfile.TemporaryDirectory() as cwd:
            pa, pb = Path(cwd) / "a", Path(cwd) / "b"
            pa.write_bytes(a)
            pb.write_bytes(b)
            args = [sys.executable, "-B", str(SCRIPTS / "compare_redfish_electrical.py"),
                    "--before", str(pa), "--after", str(pb), "--sensor-id", "fixture-rail",
                    "--quantity", "current", "--before-sha256", sha(a), "--after-sha256", sha(b)]
            result = subprocess.run(args, cwd=cwd, check=True, capture_output=True, timeout=5)
            self.assertEqual(json.loads(result.stdout), compare_current(a, b))
            pb.write_bytes(b + b" ")
            bad = subprocess.run(args, cwd=cwd, capture_output=True, timeout=5)
            self.assertEqual((bad.returncode, bad.stdout), (1, b""))
            self.assertIn(b"capture differs from expected SHA-256", bad.stderr)

    def test_golden_voltage_pair_and_receipt(self):
        root = Path(__file__).resolve().parent / "fixtures/redfish-electrical"
        a, b = (root / "sensor.json").read_bytes(), (root / "sensor-after.json").read_bytes()
        expected = json.loads((root / "expected-comparison.json").read_text())
        self.assertEqual(sha(a), expected["before"]["capture_sha256"])
        self.assertEqual(sha(b), expected["after"]["capture_sha256"])
        actual = compare(a, b, before_sha256=sha(a), after_sha256=sha(b),
                         sensor_id="fixture-rail", quantity="voltage")
        self.assertEqual(actual, expected)
        self.assertEqual(actual["result"]["delta"], {"unit": "V", "value": "0.125"})
