import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_cpu_topology import verify


def raw(**changes):
    result = dict(status="observed", package_id={"status": "unavailable"},
                  core_id={"status": "observed", "value": 0},
                  die_id={"status": "kernel_reports_unavailable"},
                  thread_siblings={"status": "observed", "cpus": [0, 8]})
    row = dict(schema_version=1, cpu=0, kind="linux_cpu_topology", scope="kernel_labels_only",
               sample_relation="separate_reads", physical_topology="not_verified",
               state_change="none", result=dict(result, **changes))
    return json.dumps(row).encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


class TopologyCheck(unittest.TestCase):
    def test_distinct_zero_sentinel_and_missing(self):
        b = raw()
        out = verify(b, 0, digest(b))
        self.assertEqual(out["result"]["core_id"]["value"], 0)
        self.assertEqual(out["result"]["die_id"]["status"], "kernel_reports_unavailable")
        self.assertEqual(out["result"]["package_id"]["status"], "unavailable")
        self.assertFalse(out["host_sampled"])

    def test_refuses_unbound_or_malformed_data(self):
        b = raw()
        for cpu, pin in ((8, digest(b)), (True, digest(b)), (0, "0"*64)):
            with self.assertRaises(ValueError):
                verify(b, cpu, pin)
        for cpus in ([8, 0], [0, 0], [True], [0x100000000]):
            b = raw(thread_siblings={"status": "observed", "cpus": cpus})
            with self.assertRaises(ValueError):
                verify(b, 0, digest(b))
        b = raw(core_id={"status": "observed", "value": -1})
        with self.assertRaises(ValueError):
            verify(b, 0, digest(b))
