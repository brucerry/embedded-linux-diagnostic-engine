"""Test offline acceptance of exact window bytes and rejection of ambiguous evidence."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pcie_runtime_pm_window import verify

DEVICE = "0000:01:00.0"


def observed():
    return dict(schema_version=1, kind="pcie_runtime_pm_window", device=DEVICE,
                status="observed", sample_relation="separate_reads",
                registration="same_pinned_registration", requested_wait_ms=250,
                elapsed_ms=251, counter_unit="milliseconds",
                runtime_active_delta={"status": "observed", "value": "0"},
                runtime_suspended_delta={"status": "not_comparable", "reason": "sample_not_observed"})


def check(row, delay=250):
    raw = json.dumps(row).encode()
    return verify(raw, DEVICE, delay, hashlib.sha256(raw).hexdigest())


class RuntimePmWindowTest(unittest.TestCase):
    def test_observed_keeps_zero_and_missing_separate(self):
        valid = check(observed())
        self.assertEqual(valid["deltas"]["runtime_active_delta"]["value"], "0")
        self.assertEqual(valid["deltas"]["runtime_suspended_delta"]["status"], "not_comparable")
        self.assertEqual(valid["reported_elapsed_ms"], 251)
        self.assertFalse(valid["device_sampled"])
        self.assertEqual(valid["hardware_identity"], "not_verified")

    def test_bad_metadata_and_elapsed_refused(self):
        for key, value in (("device", "0000:01:00.1"), ("schema_version", True),
                           ("kind", "pcie_runtime_pm"), ("requested_wait_ms", True),
                           ("requested_wait_ms", 2000), ("elapsed_ms", 249), ("elapsed_ms", 751),
                           ("elapsed_ms", 250.0), ("sample_relation", "atomic"),
                           ("registration", "matched_older_report"), ("counter_unit", "seconds"),
                           ("boot_id", "private")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                check({**observed(), key: value})
        with self.assertRaises(ValueError):
            check(observed(), delay=True)

    def test_invalid_deltas_and_checkpoints(self):
        for bad in ({"status": "observed", "value": "01"}, {"status": "observed", "value": "-1"},
                    {"status": "observed", "value": "18446744073709551616"},
                    {"status": "observed", "value": 0}, {"status": "unavailable"},
                    {"status": "not_comparable", "reason": "reset_detected", "value": "0"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check({**observed(), "runtime_active_delta": bad})
        row = observed()
        raw = json.dumps(row).encode()
        sha = hashlib.sha256(raw).hexdigest()
        with self.assertRaises(ValueError):
            verify(raw+b" ", DEVICE, 250, sha)
        duplicate = raw[:-1]+b', "status": "observed"}'
        with self.assertRaises(ValueError):
            verify(duplicate, DEVICE, 250, hashlib.sha256(duplicate).hexdigest())

    def test_unobserved_status_must_have_matching_reason_and_no_counters(self):
        row = {k: observed()[k] for k in ("schema_version", "device", "kind")}
        row.update(status="changed", reason="registration_changed")
        accepted = check(row)
        self.assertIsNone(accepted["reported_wait_ms"])
        self.assertEqual(accepted["deltas"], {})
        for bad in ({**row, "status": "unavailable"}, {**row, "reason": []},
                    {**row, "elapsed_ms": 250}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check(bad)


if __name__ == "__main__":
    unittest.main()
