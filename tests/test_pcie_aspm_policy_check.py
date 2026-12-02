import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pcie_aspm_policy import verify  # noqa: E402


def report(policy):
    return json.dumps({"schema_version": 1, "kind": "pcie_aspm_policy",
                       "scope": "global_sysfs_setting_only", "policy": policy,
                       "link_state": "not_assessed", "power": "not_assessed",
                       "execution": "none"}).encode()


class AspmPolicyCheck(unittest.TestCase):
    def test_observed_default_and_unavailable_are_distinct(self):
        for policy, value in (({"status": "observed", "value": "default"}, "default"),
                              ({"status": "unavailable"}, None)):
            raw = report(policy)
            result = verify(raw, hashlib.sha256(raw).hexdigest())
            self.assertEqual(result["value"], value)
            self.assertEqual(result["status"], policy["status"])
            self.assertEqual(result["link_state"], "not_assessed")

    def test_wrong_digest_and_false_semantics_are_refused(self):
        raw = report({"status": "observed", "value": "performance"})
        with self.assertRaisesRegex(ValueError, "expected SHA"):
            verify(raw, "0" * 64)
        for invalid in (report({"status": "unavailable", "value": "default"}),
                        report({"status": "observed", "value": "vendor"}),
                        raw.replace(b"not_assessed", b"active")):
            with self.assertRaises(ValueError):
                verify(invalid, hashlib.sha256(invalid).hexdigest())
