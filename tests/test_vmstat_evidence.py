import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_vmstat_evidence import UNITS, verify


def fixture():
    return {"schema_version": 1, "kind": "linux_vmstat_reclaim",
            "scope": "system_wide_vm_event_counters", "sampled_rate": False,
            "counters": {k: {"unit": v, "observation": {"status": "unavailable"}}
                         for k, v in UNITS.items()}}


def validate(doc):
    raw = json.dumps(doc).encode()
    return verify(raw, hashlib.sha256(raw).hexdigest())


class VmstatEvidence(unittest.TestCase):
    def test_preserves_zero_wide_and_withheld(self):
        x = fixture()
        x["counters"]["pgmajfault"]["observation"] = {
            "status": "observed", "value": "18446744073709551615"}
        x["counters"]["oom_kill"]["observation"] = {"status": "observed", "value": "0"}
        receipt = validate(x)
        self.assertEqual(receipt["counters"], x["counters"])
        self.assertEqual(receipt["boot_continuity"], "not_verified")

    def test_refuses_values_in_wrong_scope_or_unit(self):
        for item in ({"status": "observed", "value": "18446744073709551616"},
                     {"status": "observed", "value": 0},
                     {"status": "unavailable", "value": "0"},
                     {"status": "observed", "value": "00"}):
            x = fixture()
            x["counters"]["oom_kill"]["observation"] = item
            with self.assertRaises(ValueError):
                validate(x)
        x = fixture()
        x["counters"]["pswpin"]["unit"] = "events"
        with self.assertRaisesRegex(ValueError, "unexpected counter unit"):
            validate(x)
        x = fixture()
        x["sampled_rate"] = True
        with self.assertRaisesRegex(ValueError, "invalid vmstat report scope"):
            validate(x)

    def test_refuses_changed_bytes_and_duplicate_key(self):
        raw = json.dumps(fixture()).encode()
        expected = hashlib.sha256(raw).hexdigest()
        with self.assertRaisesRegex(ValueError, "differs from selected SHA-256"):
            verify(raw + b" ", expected)
        duplicate = raw.replace(b'"schema_version": 1', b'"schema_version": 1, "schema_version": 1')
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            verify(duplicate, hashlib.sha256(duplicate).hexdigest())
