import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_cpu_smt import verify

BASE = {"schema_version": 1, "kind": "linux_cpu_smt", "scope": "kernel_smt_status",
        "sample_relation": "separate_reads", "state_change": "none", "topology_verified": False,
        "result": {"status": "observed", "active": {"status": "observed", "value": False},
                   "control_policy": {"status": "observed", "value": "4"}}}


def pack(value):
    raw = json.dumps(value).encode()
    return raw, hashlib.sha256(raw).hexdigest()


class SMTChecker(unittest.TestCase):
    def test_activity_and_label_are_separate_and_unavailable_is_not_false(self):
        self.assertEqual(verify(*pack(BASE))["result"], BASE["result"])
        for label in ("on", "off", "forceoff", "notsupported", "notimplemented", "2147483647"):
            x = copy.deepcopy(BASE)
            x["result"]["control_policy"]["value"] = label
            self.assertEqual(verify(*pack(x))["result"]["control_policy"]["value"], label)
        for status in ("unavailable", "changed"):
            self.assertEqual(verify(*pack({**BASE, "result": {"status": status}}))["result"],
                             {"status": status})

    def test_invalid_status_and_control_refused(self):
        for control in (4, "04", "0", "-1", "2147483648", "on\n", True):
            x = copy.deepcopy(BASE)
            x["result"]["control_policy"]["value"] = control
            with self.assertRaises(ValueError):
                verify(*pack(x))
        for value in ("0", 0, None):
            x = copy.deepcopy(BASE)
            x["result"]["active"]["value"] = value
            with self.assertRaises(ValueError):
                verify(*pack(x))

    def test_invalid_identity_duplicates_and_false_claims_refused(self):
        raw, digest = pack(BASE)
        with self.assertRaises(ValueError):
            verify(raw + b" ", digest)
        dup = b'{"schema_version":1,' + raw[1:]
        with self.assertRaises(ValueError):
            verify(dup, hashlib.sha256(dup).hexdigest())
        for edit in ({"topology_verified": True}, {"schema_version": True}, {"state_change": "changed"}):
            with self.assertRaises(ValueError):
                verify(*pack({**BASE, **edit}))
