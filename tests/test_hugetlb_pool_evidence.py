import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_hugetlb_pool_evidence import verify


class HugeTLBPoolEvidence(unittest.TestCase):
    def observed(self):
        return {"schema_version": 1, "kind": "hugetlb_pool", "size_kib": 2048,
                "status": "observed", "counters": {
                    "nr_hugepages": {"status": "observed", "value": "18446744073709551615"},
                    "free_hugepages": {"status": "observed", "value": "0"},
                    "resv_hugepages": {"status": "unavailable"},
                    "surplus_hugepages": {"status": "invalid"}}}

    def check(self, doc, size=2048, digest=None):
        raw = json.dumps(doc).encode()
        return verify(raw, size, digest if digest is not None else hashlib.sha256(raw).hexdigest())

    def test_zero_and_missing_observations_preserved(self):
        out = self.check(self.observed())
        self.assertEqual(out["counters"], self.observed()["counters"])
        self.assertFalse(out["device_sampled"])
        self.assertFalse(out["allocation_assessed"])
        self.assertFalse(out["atomic_snapshot"])

    def test_withheld_states_cannot_carry_stale_data(self):
        for state in ("unavailable", "inaccessible", "invalid", "changed"):
            doc = self.observed()
            doc["status"] = state
            with self.assertRaises(ValueError):
                self.check(doc)
            del doc["counters"]
            self.assertNotIn("counters", self.check(doc))

    def test_rejects_bad_counter_and_status_values(self):
        for value in (0, False, "00", "-1", "18446744073709551616", ""):
            doc = self.observed()
            doc["counters"]["free_hugepages"]["value"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.check(doc)
        doc = self.observed()
        doc["counters"]["resv_hugepages"]["value"] = "1"
        with self.assertRaises(ValueError):
            self.check(doc)

    def test_requires_independent_pool_size_and_digest(self):
        for size in (0, 2049, 4096, True, 2 ** 31):
            with self.subTest(size=size), self.assertRaises(ValueError):
                self.check(self.observed(), size)
        with self.assertRaises(ValueError):
            self.check(self.observed(), digest="0" * 64)
        doc = self.observed()
        doc["size_kib"] = 2048.0
        with self.assertRaises(ValueError):
            self.check(doc)
