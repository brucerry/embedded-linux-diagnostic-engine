import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_irq_affinity import verify


def fixture():
    return {"schema_version": 1, "kind": "linux_irq_affinity", "irq": 0,
            "scope": "explicit_irq_only", "sample_relation": "separate_reads",
            "result": {"status": "observed",
                       "requested": {"status": "observed", "cpus": [0, 2, 7]},
                       "effective": {"status": "observed", "cpus": [13]}}}


def check(doc, irq=0):
    raw = json.dumps(doc).encode()
    return verify(raw, irq, hashlib.sha256(raw).hexdigest())


class IrqEvidence(unittest.TestCase):
    def test_separate_observations_need_not_match(self):
        doc = fixture()
        out = check(doc)
        self.assertEqual(out["result"], doc["result"])
        self.assertEqual(out["routing_health"], "not_assessed")
        for row in ({"status": "unavailable"}, {"status": "observed", "cpus": []}):
            doc["result"]["effective"] = row
            self.assertEqual(check(doc)["result"]["effective"], row)

    def test_list_bounds_and_no_coercion(self):
        for cpus in ([1, 1], [2, 0], [-1], [True], [2**32], list(range(8193))):
            with self.subTest(size=len(cpus)):
                doc = fixture()
                doc["result"]["effective"]["cpus"] = cpus
                with self.assertRaisesRegex(ValueError, "invalid observed IRQ CPU list"):
                    check(doc)

    def test_selection_digest_and_refusal(self):
        with self.assertRaisesRegex(ValueError, "selection"):
            check(fixture(), 1)
        with self.assertRaisesRegex(ValueError, "differs"):
            verify(json.dumps(fixture()).encode(), 0, "0" * 64)
        doc = fixture()
        doc["result"] = {"status": "irq_entry_changed"}
        self.assertEqual(check(doc)["result"], doc["result"])
        doc["result"]["requested"] = {"status": "observed", "cpus": [0]}
        with self.assertRaisesRegex(ValueError, "invalid IRQ refusal"):
            check(doc)
