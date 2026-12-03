import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_cpu_idle_state import verify


def encode(result, **overrides):
    fields = dict(schema_version=1, kind="linux_cpu_idle_state", cpu=0, state_index=2,
                  scope="kernel_idle_state_descriptor", sample_relation="separate_reads",
                  runtime_residency_measured=False, state_change="none", result=result)
    return json.dumps(fields | overrides).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class IdleDescriptorEvidence(unittest.TestCase):
    def setUp(self):
        self.state = dict(status="observed", name={"status": "observed", "value": "C2"},
                          exit_latency_us={"status": "observed", "value": "0"},
                          target_residency_us={"status": "unavailable"},
                          disabled={"status": "observed", "value": False})

    def test_keeps_zero_unavailable_and_enabled_separate(self):
        for state in (self.state, {"status": "unavailable"}, {"status": "changed"}):
            raw = encode(state)
            verified = verify(raw, 0, 2, digest(raw))
            self.assertEqual(verified["result"], state)
            self.assertFalse(verified["host_sampled"])

    def test_refuses_wrong_owner_digest_and_false_metric(self):
        raw = encode(self.state)
        with self.assertRaises(ValueError):
            verify(raw, 0, 3, digest(raw))
        with self.assertRaises(ValueError):
            verify(raw, 0, 2, "0" * 64)
        bad = (encode(self.state, state_index=False),
               encode(self.state, runtime_residency_measured=True),
               raw.replace(b'"cpu": 0', b'"cpu": 0, "cpu": 0'),
               encode(self.state | {"disabled": {"status": "observed", "value": 0}}),
               encode(self.state | {"exit_latency_us": {"status": "observed", "value": "18446744073709551616"}}),
               encode(self.state | {"target_residency_us": {"status": "unavailable", "value": "0"}}))
        for value in bad:
            with self.subTest(value=value), self.assertRaises(ValueError):
                verify(value, 0, 2, digest(value))
