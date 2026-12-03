import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import plan_hub_block_zoned as zoned

FIX = ROOT / "tests/fixtures/block-zoned"
CAPS = (FIX / "caps.json").read_bytes()
ARM = (FIX / "arm-fixture.json").read_bytes()
NATIVE = (FIX / "native-loop0.json").read_bytes()
ABSENT = (FIX / "native-absent.json").read_bytes()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def evaluate(b, device, d=None):
    return zoned.verify(CAPS, digest(CAPS), {"id": "block-zoned", "device": device}, b, d or digest(b))


class BlockZonedReports(unittest.TestCase):
    def test_host_managed_preserves_exact_count_zero_and_missing(self):
        r = evaluate(ARM, "zoned0")
        self.assertFalse(r["canExecute"])
        self.assertFalse(r["zoneCommandIssued"])
        self.assertEqual(r["evidence"]["nr_zones"]["value"], "18446744073709551615")
        self.assertEqual(r["limitInterpretation"], {
            "max_open_zones": "no_limit_reported",
            "max_active_zones": "not_observed",
        })

    def test_nonzoned_observed_zero_is_never_unlimited(self):
        data = json.loads(NATIVE)
        data["result"]["max_open_zones"] = {"status": "observed", "value": "0"}
        r = evaluate(json.dumps(data).encode(), "loop0")
        self.assertEqual(r["limitInterpretation"]["max_open_zones"], "not_applicable")

    def test_withheld_model_does_not_interpret_zero(self):
        data = json.loads(ARM)
        data["result"]["model"] = {"status": "unavailable"}
        r = evaluate(json.dumps(data).encode(), "zoned0")
        self.assertEqual(r["limitInterpretation"]["max_open_zones"], "unknown_model")

    def test_device_absence_preserved(self):
        r = evaluate(ABSENT, "absent_eld_0")
        self.assertEqual(r["evidence"], {"status": "unavailable"})
        self.assertEqual(r["limitInterpretation"], {})

    def test_malformed_evidence_refused(self):
        data = json.loads(ARM)
        for name, value in [
            ("nr_zones", {"status": "observed", "value": 0}),
            ("nr_zones", {"status": "observed", "value": "00"}),
            ("nr_zones", {"status": "observed", "value": "18446744073709551616"}),
            ("model", {"status": "observed", "value": "other"}),
            ("max_active_zones", {"status": "unavailable", "value": "0"}),
        ]:
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                changed = copy.deepcopy(data)
                changed["result"][name] = value
                evaluate(json.dumps(changed).encode(), "zoned0")
        with self.assertRaises(ValueError):
            evaluate(ARM.replace(b'"device_opened":false', b'"device_opened":true'), "zoned0")
        with self.assertRaises(ValueError):
            evaluate(ARM, "loop0")
        with self.assertRaises(ValueError):
            evaluate(ARM, "zoned0", "0" * 64)
