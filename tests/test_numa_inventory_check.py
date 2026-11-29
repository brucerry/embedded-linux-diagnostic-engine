import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_hub_evidence import read_bounded
from check_numa_inventory import CAP, verify


def capture(nodes):
    raw = json.dumps({"schema_version": 1, "scope": "linux_numa_inventory",
                      "nodes": nodes}).encode()
    return raw, hashlib.sha256(raw).hexdigest()


class NumaInventoryCheck(unittest.TestCase):
    def test_preserves_zero_and_unavailable(self):
        nodes = {"status": "observed", "value": [
            {"node_id": 0, "cpu_ids": {"status": "observed", "value": []},
             "memory_total_bytes": {"status": "observed", "value": "0"}},
            {"node_id": 2, "cpu_ids": {"status": "unavailable"},
             "memory_total_bytes": {"status": "inaccessible"}}]}
        out = verify(*capture(nodes))
        self.assertEqual(out["nodes"], nodes)
        self.assertFalse(out["device_sampled"])
        self.assertEqual(out["hardware_identity"], "not_verified")

    def test_binding_and_inconsistent_coverage(self):
        raw, digest = capture({"status": "changed_during_read"})
        self.assertEqual(verify(raw, digest)["nodes"], {"status": "changed_during_read"})
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            verify(raw + b" ", digest)
        with self.assertRaisesRegex(ValueError, "node count"):
            verify(*capture({"status": "observed", "value": []}))


    def test_bounded_capture_read_rejects_oversize_file_and_symlink(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "capture"
            path.write_bytes(b"x" * (CAP + 1))
            with self.assertRaisesRegex(ValueError, "bounded"):
                read_bounded(path, max_bytes=CAP)
            path.write_bytes(b"x" * CAP)
            self.assertEqual(len(read_bounded(path, max_bytes=CAP)), CAP)
            alias = Path(work) / "symlink"
            alias.symlink_to(path)
            with self.assertRaises(OSError):
                read_bounded(alias, max_bytes=CAP)
