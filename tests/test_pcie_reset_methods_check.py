"""A matching saved report remains an observation, not reset permission."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pcie_reset_methods import verify

BDF = "0000:01:00.0"
BASE = dict(schema_version=1, kind="pcie_reset_methods", device=BDF, execution="none")


def observed(values):
    return dict(BASE, status="observed", reset_effect="not_assessed",
                reset_methods={"status": "observed", "ordered_labels": values})


def check(row):
    raw = json.dumps(row).encode()
    return verify(raw, BDF, hashlib.sha256(raw).hexdigest())


class ResetMethodsCheck(unittest.TestCase):
    def test_preserves_order_and_empty(self):
        row = check(observed(["flr", "pm"]))
        self.assertEqual(row["ordered_labels"], ["flr", "pm"])
        self.assertEqual(row["reset_safety"], "not_assessed")
        self.assertFalse(row["device_sampled"])
        self.assertEqual(check(observed([]))["ordered_labels"], [])
        withheld = check(dict(observed([]), reset_methods={"status": "unavailable"}))
        self.assertEqual(withheld["methods_status"], "unavailable")
        self.assertIsNone(withheld["ordered_labels"])
        self.assertIsNone(check(dict(BASE, status="changed"))["ordered_labels"])

    def test_refuses_bad_labels_and_claims(self):
        for row in (observed(["pm", "pm"]), observed(["../reset"]), observed([0]),
                    observed(["a"*33]), observed(["F"]), observed([f"x{i}" for i in range(17)]),
                    dict(observed([]), execution="reset"), dict(observed([]), reset_effect="safe"),
                    dict(observed([]), device="0000:01:00.1"), dict(observed([]), schema_version=True),
                    dict(observed([]), status="changed")):
            with self.subTest(row=row), self.assertRaises(ValueError):
                check(row)
        raw = json.dumps(observed([])).encode()
        with self.assertRaises(ValueError):
            verify(raw+b" ", BDF, hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    unittest.main()
