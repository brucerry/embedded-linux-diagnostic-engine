"""Saved D3cold policy is not live state or power draw."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pci_d3cold_policy import verify

BDF = "0000:01:00.0"
BASE = dict(schema_version=1, kind="pci_d3cold_policy", device=BDF,
            scope="kernel_policy_bit_only", power_state="not_assessed",
            power_draw="not_assessed", state_change="none",
            policy={"status": "observed", "allowed": False})


def accepted(row):
    raw = json.dumps(row).encode()
    return verify(raw, BDF, hashlib.sha256(raw).hexdigest())


class D3coldPolicyCheck(unittest.TestCase):
    def test_policy_false_is_not_missing(self):
        for status, allowed in [("observed", True), ("observed", False),
                                ("unavailable", None), ("changed", None)]:
            with self.subTest(status=status, allowed=allowed):
                policy = {"status": status}
                if status == "observed":
                    policy["allowed"] = allowed
                out = accepted(dict(BASE, policy=policy))
                self.assertIs(out["allowed"], allowed)
                self.assertEqual(out["status"], status)
                self.assertEqual(out["power_state"], "not_assessed")
                self.assertFalse(out["device_sampled"])

    def test_refuses_claims_distinct_selection_and_non_boolean_bits(self):
        bad = [dict(BASE, power_state="D3cold"), dict(BASE, power_draw=0),
               dict(BASE, state_change="changed"), dict(BASE, schema_version=True),
               dict(BASE, device="0000:01:00.1"),
               dict(BASE, policy=dict(status="unavailable", allowed=None))]
        bad.extend(dict(BASE, policy=dict(status="observed", allowed=x)) for x in (0, 1, [], "1"))
        for row in bad:
            with self.subTest(row=row), self.assertRaises(ValueError):
                accepted(row)
        raw = json.dumps(BASE).encode()
        with self.assertRaises(ValueError):
            verify(raw+b" ", BDF, hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    unittest.main()
