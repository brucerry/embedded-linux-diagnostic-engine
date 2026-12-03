import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_cpu_idle_driver import verify


BASE = {"schema_version": 1, "kind": "linux_cpu_idle_driver",
        "scope": "kernel_cpuidle_policy_labels", "sample_relation": "separate_reads",
        "runtime_residency_measured": False, "state_change": "none",
        "result": {"status": "observed", "driver": {"status": "observed", "value": "intel_idle"},
                   "governor": {"status": "unavailable"}, "governor_attribute": "current_governor_ro"}}


def packed(value):
    raw = json.dumps(value).encode()
    return raw, hashlib.sha256(raw).hexdigest()


class IdleDriverChecker(unittest.TestCase):
    def test_accepts_labels_and_distinct_unavailable_result(self):
        self.assertFalse(verify(*packed(BASE))["host_sampled"])
        self.assertEqual(verify(*packed({**BASE, "result": {"status": "unavailable"}}))["result"],
                         {"status": "unavailable"})

    def test_rejects_digest_scope_selector_and_invalid_labels(self):
        raw, digest = packed(BASE)
        with self.assertRaises(ValueError):
            verify(raw + b" ", digest)
        for value in (
            {**BASE, "runtime_residency_measured": True},
            {**BASE, "schema_version": True},
            {**BASE, "result": {**BASE["result"], "governor_attribute": "available_governors"}},
            {**BASE, "result": {"status": "changed", "driver": {"status": "unavailable"}}},
        ):
            with self.assertRaises(ValueError):
                verify(*packed(value))
        for label in ("a b", "none", "x" * 129, "foo/bar"):
            value = copy.deepcopy(BASE)
            value["result"]["driver"]["value"] = label
            with self.assertRaises(ValueError):
                verify(*packed(value))
