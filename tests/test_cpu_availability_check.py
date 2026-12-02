import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_cpu_availability import verify


def make(**changes):
    report = dict(schema_version=1, kind="linux_cpu_availability", scope="kernel_cpu_masks_only",
                  sample_relation="separate_reads", process_affinity="not_assessed",
                  state_change="none", online={"status": "observed", "cpus": [0, 4]},
                  present={"status": "observed", "cpus": []},
                  possible={"status": "unavailable"},
                  offline={"status": "observed", "cpus": [99, 0xffffffff]})
    return json.dumps(dict(report, **changes)).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class CPUAvailabilityCheck(unittest.TestCase):
    def test_keeps_independent_masks_without_imputing(self):
        raw = make()
        out = verify(raw, digest(raw))
        self.assertFalse(out["host_sampled"])
        self.assertEqual(out["masks"]["offline"]["cpus"], [99, 0xffffffff])
        self.assertEqual(out["masks"]["present"]["count"], 0)
        self.assertIsNone(out["masks"]["possible"]["count"])

    def test_rejects_bad_order_type_policy_or_digest(self):
        for cpus in ([2, 1], [2, 2], [True], [0x100000000], [-1], list(range(8193))):
            raw = make(online={"status": "observed", "cpus": cpus})
            with self.subTest(cpus=cpus[:2]), self.assertRaises(ValueError):
                verify(raw, digest(raw))
        for raw in (make(schema_version=True), make(process_affinity="proved"),
                    make(offline={"status": "unavailable", "cpus": []})):
            with self.assertRaises(ValueError):
                verify(raw, digest(raw))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            verify(make(), "0"*64)
