import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_kernel_taint_evidence import verify


def sample(status="observed", **data):
    return {"schema_version": 1, "kind": "kernel_taint", "status": status, **data}


class KernelTaintCheck(unittest.TestCase):
    def check(self, report):
        raw = json.dumps(report).encode()
        return verify(raw, hashlib.sha256(raw).hexdigest())

    def test_differs_zero_unavailable_and_unknown_high_bits(self):
        zero = self.check(sample(mask="0", documented_set_bits=[], unmapped_set_bits=[]))
        self.assertEqual(zero["observation"]["mask"], "0")
        self.assertIsNone(self.check(sample("unavailable"))["observation"])
        bit63 = self.check(sample(mask=str(1 << 63), documented_set_bits=[], unmapped_set_bits=[63]))
        self.assertEqual(bit63["observation"]["unmapped_set_bits"], [63])
        self.assertEqual(bit63["root_cause"], "not_assessed")

    def test_rejects_changed_bytes_and_rehashed_wrong_bits(self):
        raw = json.dumps(sample("unavailable")).encode()
        with self.assertRaisesRegex(ValueError, "differs from selected SHA-256"):
            verify(raw + b" ", hashlib.sha256(raw).hexdigest())
        for record in (sample(mask="1", documented_set_bits=[False], unmapped_set_bits=[]),
                       sample(mask="4096", documented_set_bits=[], unmapped_set_bits=[]),
                       sample("invalid", mask="0")):
            with self.subTest(record=record), self.assertRaises(ValueError):
                self.check(record)
