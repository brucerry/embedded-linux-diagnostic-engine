import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_thp_policy_evidence import verify


def capture(**patch):
    data = {"schema_version": 1, "kind": "transparent_hugepage_policy",
            "scope": "global_sysfs_settings_only",
            "enabled": {"status": "observed", "value": "never"},
            "defrag": {"status": "unavailable"}}
    return json.dumps({**data, **patch}).encode()


class ThpPolicyEvidence(unittest.TestCase):
    def test_mixed_states_are_preserved_without_qualification(self):
        raw = capture()
        row = verify(raw, hashlib.sha256(raw).hexdigest())
        self.assertEqual(row["observations"]["enabled"]["value"], "never")
        self.assertEqual(row["observations"]["defrag"], {"status": "unavailable"})
        self.assertFalse(row["allocation_assessed"])
        self.assertFalse(row["device_sampled"])

    def test_wrong_digest_scope_and_copied_policy_fail(self):
        for raw in (capture(scope="all_sizes"), capture(schema_version=True),
                    capture(enabled={"status": "observed", "value": "defer+madvise"}),
                    capture(defrag={"status": "unavailable", "value": "never"}),
                    b'{"scope":"first","scope":"second"}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                verify(raw, hashlib.sha256(raw).hexdigest())
        with self.assertRaises(ValueError):
            verify(capture(), "0" * 64)
