import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_cpu_idle_accounting import verify

BASE = {"schema_version": 1, "kind": "linux_cpu_idle_accounting",
        "cpu": 0, "state_index": 2, "scope": "kernel_cpuidle_accounting",
        "sample_relation": "separate_reads", "hardware_residency_measured": False,
        "state_change": "none",
        "result": {"status": "observed", "usage": {"status": "observed", "value": "0"},
                   "kernel_accounted_time_us": {"status": "observed", "value": "18446744073709551615"},
                   "rejected": {"status": "unavailable"}}}


def packed(value):
    raw = json.dumps(value).encode()
    return raw, hashlib.sha256(raw).hexdigest()


class IdleAccountingChecker(unittest.TestCase):
    def test_zero_maximum_and_unavailable_remain_distinct(self):
        report = verify(*packed(BASE), 0, 2)
        self.assertFalse(report["host_sampled"])
        self.assertEqual(report["result"], BASE["result"])
        changed = {"status": "changed"}
        self.assertEqual(verify(*packed({**BASE, "result": changed}), 0, 2)["result"], changed)

    def test_refuses_identity_schema_digest_and_duplicate_keys(self):
        raw, digest = packed(BASE)
        for cpu, state in ((True, 2), (0, 4096), (1, 2), (0, 3)):
            with self.assertRaises(ValueError):
                verify(raw, digest, cpu, state)
        with self.assertRaises(ValueError):
            verify(raw + b" ", digest, 0, 2)
        dup = b'{"cpu":0,' + raw[1:]
        with self.assertRaises(ValueError):
            verify(dup, hashlib.sha256(dup).hexdigest(), 0, 2)
        for edit in ({"cpu": False}, {"hardware_residency_measured": True}, {"schema_version": True}):
            with self.assertRaises(ValueError):
                verify(*packed({**BASE, **edit}), 0, 2)

    def test_refuses_noncanonical_and_withheld_numeric_values(self):
        for field in ({"status": "observed", "value": v} for v in
                      (0, "00", "+1", "-1", "1e3", "18446744073709551616", "1\n")):
            report = copy.deepcopy(BASE)
            report["result"]["usage"] = field
            with self.assertRaises(ValueError):
                verify(*packed(report), 0, 2)
        report = copy.deepcopy(BASE)
        report["result"]["rejected"]["value"] = "0"
        with self.assertRaises(ValueError):
            verify(*packed(report), 0, 2)
