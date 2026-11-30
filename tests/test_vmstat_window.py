import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_vmstat_window import BASE, UNITS, verify


def fixture():
    doc = {"schema_version": 1, "kind": "linux_vmstat_window", "scope": "system_wide_vm_event_counters",
           "requested_wait_ms": 25, "sampled_rate": False, "status": "observed",
           "continuity": "same_open_proc_file_and_boot", "sample_start_interval_ms": 25,
           "counters": {k: {"unit": unit, "result": {"status": "not_comparable",
                                                    "before_status": "unavailable", "after_status": "observed"}}
                        for k, unit in UNITS.items()}}
    doc["counters"]["pgmajfault"]["result"] = {
        "status": "observed", "before": "9007199254740992", "after": "9007199254740993", "delta": "1"}
    doc["counters"]["oom_kill"]["result"] = {
        "status": "decreased_or_reset", "before": "1", "after": "0"}
    return doc


def validate(doc):
    raw = json.dumps(doc).encode()
    return verify(raw, hashlib.sha256(raw).hexdigest())


class VmstatWindowEvidence(unittest.TestCase):
    def test_preserves_precise_delta_and_withheld_status(self):
        doc = fixture()
        receipt = validate(doc)
        self.assertEqual(receipt["window"], doc)
        self.assertEqual(receipt["boot_continuity"], "not_verified")
        self.assertFalse(receipt["device_sampled"])

    def test_refusal_has_no_counter_payload(self):
        doc = {k: v for k, v in fixture().items() if k in BASE}
        doc.update(status="not_comparable", reason="boot_identity_changed_or_unavailable")
        self.assertEqual(validate(doc)["window"], doc)
        doc["counters"] = {}
        with self.assertRaisesRegex(ValueError, "invalid refused window"):
            validate(doc)

    def test_rejects_bad_delta_decrease_and_availability(self):
        for key, edit, msg in (
            ("pgmajfault", {"delta": "0"}, "delta mismatch"),
            ("pgmajfault", {"after": "18446744073709551616"}, "invalid unsigned"),
            ("oom_kill", {"after": "1"}, "invalid decrease"),
            ("pswpin", {"before_status": "observed"}, "invalid withheld"),
        ):
            with self.subTest(key=key, edit=edit):
                doc = fixture()
                doc["counters"][key]["result"].update(edit)
                with self.assertRaisesRegex(ValueError, msg):
                    validate(doc)

    def test_rejects_short_interval_extra_fields_and_wrong_bytes(self):
        doc = fixture()
        doc["sample_start_interval_ms"] = 24
        with self.assertRaisesRegex(ValueError, "invalid elapsed interval"):
            validate(doc)
        doc = fixture()
        doc["boot_id"] = "private"
        with self.assertRaisesRegex(ValueError, "invalid observed window"):
            validate(doc)
        with self.assertRaisesRegex(ValueError, "differs"):
            verify(json.dumps(fixture()).encode(), "0" * 64)
