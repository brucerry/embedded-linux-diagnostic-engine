from pathlib import Path
import hashlib
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pcie_runtime_pm import verify

BDF = "0000:01:00.0"
BASE = {"schema_version": 1, "kind": "pcie_runtime_pm", "device": BDF}


def report(**fields):
    return {**BASE, "status": "observed", "sample_relation": "separate_reads",
            "counter_unit": "milliseconds",
            "runtime_status": {"status": "observed", "value": "unsupported"},
            "runtime_active_time": {"status": "observed", "value": "0"},
            "runtime_suspended_time": {"status": "unavailable"}, **fields}


def verify_fixture(d):
    raw = json.dumps(d).encode()
    return verify(raw, BDF, hashlib.sha256(raw).hexdigest())


class PcieRuntimeEvidenceTests(unittest.TestCase):
    def test_preserves_valid_states_and_counter_boundaries(self):
        r = verify_fixture(report())
        self.assertFalse(r["device_sampled"])
        self.assertEqual(r["fields"]["runtime_status"]["value"], "unsupported")
        self.assertEqual(r["fields"]["runtime_active_time"]["value"], "0")
        self.assertEqual(r["fields"]["runtime_suspended_time"], {"status": "unavailable"})
        r = verify_fixture(report(runtime_active_time={"status": "observed", "value": "18446744073709551615"}))
        self.assertEqual(r["fields"]["runtime_active_time"]["value"], "18446744073709551615")

    def test_rejects_bad_values_and_claims(self):
        for fields in ({"schema_version": True}, {"sample_relation": "atomic"},
                       {"counter_unit": "seconds"}, {"runtime_status": {"status": "observed", "value": "D0"}},
                       {"runtime_active_time": {"status": "observed", "value": 0}},
                       {"runtime_active_time": {"status": "observed", "value": "00"}},
                       {"runtime_active_time": {"status": "observed", "value": "18446744073709551616"}},
                       {"runtime_suspended_time": {"status": "unavailable", "value": "0"}},
                       {"status": "changed"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                verify_fixture(report(**fields))

    def test_changed_has_no_observation(self):
        r = verify_fixture({**BASE, "status": "changed"})
        self.assertEqual(r["sample_relation"], "not_observed")
        self.assertEqual(r["fields"], {})

    def test_digest_selector_and_duplicate_key_checks(self):
        clean = json.dumps(report()).encode()
        digest = hashlib.sha256(clean).hexdigest()
        for device, sha in [("0000:02:00.0", digest), (BDF, None), (BDF, "0"*64)]:
            with self.subTest(device=device, digest=sha), self.assertRaises(ValueError):
                verify(clean, device, sha)
        duplicate = clean[:-1] + b', "status":"observed"}'
        with self.assertRaises(ValueError):
            verify(duplicate, BDF, hashlib.sha256(duplicate).hexdigest())
