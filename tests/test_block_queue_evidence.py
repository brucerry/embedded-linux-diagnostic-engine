import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_block_queue_evidence import verify  # noqa: E402


class BlockQueueEvidence(unittest.TestCase):
    def setUp(self):
        self.report = {"schema_version": 1, "kind": "block_queue_profile",
                       "scope": "selected_queue_attributes_only", "device": "sda",
                       "status": "observed", "logical_block_size": {"status": "observed", "bytes": "512"},
                       "physical_block_size": {"status": "observed", "bytes": "4096"},
                       "minimum_io_size": {"status": "observed", "bytes": "4096"},
                       "optimal_io_size": {"status": "unavailable"},
                       "rotational": {"status": "observed", "value": False}}

    def check(self, device="sda", digest=None):
        raw = json.dumps(self.report).encode()
        return verify(raw, device, digest or hashlib.sha256(raw).hexdigest())

    def test_preserves_reported_geometry_without_inference(self):
        result = self.check()
        self.assertEqual(result["observations"]["optimal_io_size"], {"status": "unavailable"})
        self.assertEqual(result["observations"]["physical_block_size"]["bytes"], "4096")
        self.assertIs(result["observations"]["rotational"]["value"], False)
        self.assertEqual(result["media_type"], "not_assessed")
        with self.assertRaises(ValueError):
            self.check(device="sdb")
        with self.assertRaises(ValueError):
            self.check(digest="0" * 64)

    def test_invalid_or_noncanonical_observed_fields_rejected(self):
        for value in ("0", 0, "04096", "-1", str(2**64)):
            self.report["logical_block_size"]["bytes"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.check()
        self.report["logical_block_size"]["bytes"] = "512"
        self.report["rotational"]["value"] = 0
        with self.assertRaises(ValueError):
            self.check()
        self.report["status"] = "changed"
        with self.assertRaises(ValueError):
            self.check()
