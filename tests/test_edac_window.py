import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_edac_window import verify


def value(n):
    return {"status": "observed", "value": str(n)}


def snapshot(n, age=100):
    return {"status": "observed", "seconds_since_reset": value(age),
            "counters": {"ce_count": value(n), "ue_count": {"status": "unavailable"}}}


def fixture():
    return {"schema_version": 1, "kind": "linux_edac_memory", "source": "linux_sysfs",
            "controller": "mc0", "result": {
                "requested_wait_ms": 25, "observation_window_ms": 25,
                "before": snapshot(2**64 - 2), "after": snapshot(2**64 - 1),
                "delta": {"status": "compared", "counters": {
                    "ce_count": value(1), "ue_count": {"status": "unavailable"}}}}}


def validate(doc, controller="mc0"):
    raw = json.dumps(doc).encode()
    return verify(raw, controller, hashlib.sha256(raw).hexdigest())


class EdacWindow(unittest.TestCase):
    def test_precise_math_and_identity_limit(self):
        out = validate(fixture())
        self.assertEqual(out["result"]["delta"]["counters"]["ce_count"], value(1))
        self.assertEqual(out["controller_continuity"], "not_verified")

    def test_not_comparable_reasons(self):
        for reason, a, b in (
            ("controller_observation_unavailable", {"status": "unavailable"}, {"status": "unavailable"}),
            ("reset_age_decreased", snapshot(1, 200), snapshot(2)),
            ("reset_continuity_indeterminate", snapshot(1, 1), snapshot(2, 1)),
            ("counter_decreased", snapshot(3), snapshot(2)),
            ("controller_changed", snapshot(1), snapshot(2)),
        ):
            with self.subTest(reason=reason):
                doc = fixture()
                doc["result"].update(before=a, after=b, delta={"status": "not_comparable", "reason": reason})
                self.assertEqual(validate(doc)["result"]["delta"]["reason"], reason)
                doc["result"]["delta"]["reason"] = "invented_reason"
                with self.assertRaisesRegex(ValueError, "delta disagrees"):
                    validate(doc)

    def test_rejects_changed_selection_arithmetic_and_interval(self):
        with self.assertRaisesRegex(ValueError, "selection"):
            validate(fixture(), "mc1")
        doc = fixture()
        doc["result"]["delta"]["counters"]["ce_count"] = value(0)
        with self.assertRaisesRegex(ValueError, "delta disagrees"):
            validate(doc)
        doc = fixture()
        doc["result"]["observation_window_ms"] = 24
        with self.assertRaisesRegex(ValueError, "interval"):
            validate(doc)
