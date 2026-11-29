"""Controller checks must not conflate missing counters with observed zero."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_block_stats_evidence import FIELDS, verify  # noqa: E402


class BlockStatsEvidence(unittest.TestCase):
    def document(self, count):
        return {"schema_version": 1, "kind": "block_io_counters", "device": "sda",
                "scope": "block_layer_counters_only", "status": "observed",
                "field_count": count, "counters": dict.fromkeys(FIELDS[:count], "0"),
                "throughput_measured": False}

    def verify(self, report, device="sda", digest=None):
        raw = json.dumps(report).encode()
        return verify(raw, device, digest or hashlib.sha256(raw).hexdigest())

    def test_all_layouts_preserve_exact_u64_and_omitted_fields(self):
        for count in (11, 15, 17):
            doc = self.document(count)
            doc["counters"]["read_sectors_512"] = str(2**64 - 1)
            result = self.verify(doc)
            self.assertEqual(result["counters"], doc["counters"])
            self.assertEqual("flush_ms" in result["counters"], count == 17)
            self.assertFalse(result["throughput_measured"])

    def test_rejects_wrong_layout_digest_device_and_counter_encoding(self):
        doc = self.document(11)
        for bad in (0, "00", str(2**64), "1.0", "-1", True):
            doc["counters"]["in_flight"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.verify(doc)
        doc = self.document(11)
        with self.assertRaises(ValueError):
            self.verify(doc, device="sdb")
        with self.assertRaises(ValueError):
            self.verify(doc, digest="0" * 64)
        doc["counters"]["flush_ms"] = "0"
        with self.assertRaises(ValueError):
            self.verify(doc)

    def test_no_counters_for_changed_device(self):
        doc = self.document(17)
        doc["status"] = "changed"
        with self.assertRaises(ValueError):
            self.verify(doc)
        for key in ("field_count", "counters", "throughput_measured"):
            doc.pop(key)
        self.assertIsNone(self.verify(doc)["field_count"])
