import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_kernel_clocksource import BASE, verify


def recorded(value):
    return {"status": "observed", "value": value}


def capture(**values):
    return json.dumps({**BASE, "active_label_comparison": "same_label",
                       "active_before": recorded("tsc"), "active_after": recorded("tsc"),
                       "listed_sources": {"status": "observed", "values": ["tsc", "hpet"]},
                       **values}).encode()


class ClocksourceEvidenceTests(unittest.TestCase):
    def test_observation_is_not_continuity_or_accuracy(self):
        r = capture(active_after=recorded("hpet"), active_label_comparison="different_labels")
        s = verify(r, hashlib.sha256(r).hexdigest())
        self.assertEqual(s["active_label_comparison"], "different_labels")
        self.assertEqual(s["continuity"], "not_assessed")
        self.assertEqual(s["accuracy"], "not_assessed")
        self.assertFalse(s["device_sampled"])
        unavailable = capture(active_after={"status": "unavailable"},
                              active_label_comparison="not_assessed")
        self.assertEqual(verify(unavailable)["digest_selection"], "unbound")

    def test_rejects_false_agreement_invalid_labels_and_foreign_pin(self):
        for data in (capture(active_after=recorded("hpet")), capture(active_before=recorded("/tmp/tsc")),
                     capture(listed_sources={"status": "observed", "values": ["tsc", "tsc"]}),
                     capture(active_after={"status": "invalid", "value": "tsc"}),
                     capture(schema_version=True), capture(scope="other"),
                     b'{"schema_version":1,' + capture()[1:]):
            with self.assertRaises(ValueError):
                verify(data)
        with self.assertRaises(ValueError):
            verify(capture(), "0"*64)
