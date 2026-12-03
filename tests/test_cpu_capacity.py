import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_cpu_capacity import verify


def report(result, **overrides):
    baseline = dict(schema_version=1, kind="linux_cpu_capacity", scope="kernel_scheduler_scale",
                    cpu=0, performance_measured=False, state_change="none", result=result)
    return json.dumps(baseline | overrides).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class CapacityEvidence(unittest.TestCase):
    def test_zero_unavailable_and_upper_bound_are_distinct(self):
        for result in ({"status": "observed", "value": "0"},
                       {"status": "observed", "value": "18446744073709551615"},
                       {"status": "unavailable"}, {"status": "changed"}):
            raw = report(result)
            output = verify(raw, 0, digest(raw))
            self.assertEqual(output["result"], result)
            self.assertFalse(output["host_sampled"])

    def test_refuses_mismatch_duplicates_overflow_and_extra_fields(self):
        held = {"status": "unavailable"}
        raw = report(held)
        for wrong in (report(held, cpu=1), report(held, cpu=False),
                      report(held, performance_measured=0),
                      raw.replace(b'"cpu": 0', b'"cpu": 0, "cpu": 0'),
                      report({**held, "value": "0"}),
                      report({"status": "observed", "value": "00"}),
                      report({"status": "observed", "value": "18446744073709551616"}),
                      report({"status": "observed", "value": 0})):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                verify(wrong, 0, digest(wrong))
        with self.assertRaises(ValueError):
            verify(raw, 0, "0" * 64)
