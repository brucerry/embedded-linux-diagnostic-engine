import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import plan_hub_block_transfer_limits as verifier

F = ROOT / "tests" / "fixtures" / "block-transfer-limits"
CAP = (F / "caps.json").read_bytes()
NATIVE = (F / "native.json").read_bytes()
ABSENT = (F / "absent.json").read_bytes()

def sha(x):
    return hashlib.sha256(x).hexdigest()

def verify(raw, device="loop0"):
    if isinstance(raw, dict):
        raw = json.dumps(raw).encode()
    return verifier.verify(CAP, sha(CAP), device, raw, sha(raw))

class TransferEvidence(unittest.TestCase):
    def test_actual_saved_results(self):
        self.assertEqual(verify(NATIVE)["evidence"]["status"], "observed")
        self.assertEqual(verify(ABSENT, "absent_eld_0")["evidence"], {"status":"unavailable"})
        self.assertFalse(verify(NATIVE)["canExecute"])

    def test_preserves_observed_zero_unavailable_and_full_width(self):
        d = json.loads(NATIVE)
        d["result"]["configured_request_limit"] = {"status":"observed","unit":"bytes","value":"0"}
        d["result"]["hardware_transfer_limit"] = {"status":"inaccessible"}
        d["result"]["max_segments"] = {"status":"observed","unit":"count","value":"18446744073709551615"}
        self.assertEqual(verify(d)["evidence"], d["result"])

    def test_refuses_units_truncated_caps_ambiguity_and_wrong_digest(self):
        for row in [
            {"status":"observed","unit":"count","value":"1024"},
            {"status":"observed","unit":"bytes","value":"1"},
            {"status":"observed","unit":"bytes","value":"18446744073709551616"},
            {"status":"observed","unit":"bytes","value":"00"},
            {"status":"observed","unit":"bytes","value":1024},
            {"status":"inaccessible","value":"0"},
        ]:
            d = json.loads(NATIVE)
            d["result"]["configured_request_limit"] = row
            with self.subTest(row=row), self.assertRaises(ValueError):
                verify(d)
        with self.assertRaises(ValueError):
            verify(NATIVE, "nvme0n1")
        with self.assertRaises(ValueError):
            verify(NATIVE.replace(b'"scope":', b'"scope":null,"scope":', 1))
        with self.assertRaises(ValueError):
            verifier.verify(CAP, "0"*64, "loop0", NATIVE, sha(NATIVE))
        with self.assertRaises(ValueError):
            verifier.verify(CAP, sha(CAP), "loop0", NATIVE, "0"*64)
        bad_cap = b'{"os_target":"linux","capabilities_schema_version":1,"contracts":{}}'
        with self.assertRaises(ValueError):
            verifier.verify(bad_cap, sha(bad_cap), "loop0", NATIVE, sha(NATIVE))
