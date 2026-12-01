import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from import_rdma_comparison_evidence import make_receipt

FIX = Path(__file__).with_name("fixtures")
REPORT = (FIX / "rdma-passive-rxe-report.json").read_bytes()
CAPTURE = (FIX / "rdma-rxe-fallback.json").read_bytes()
sha = lambda raw: hashlib.sha256(raw).hexdigest()


class RdmaComparisonReceipt(unittest.TestCase):
    def receipt(self, capture=CAPTURE):
        return make_receipt(REPORT, capture, "rxe0", 1, sha(REPORT), sha(capture))

    def test_matched_receipt_does_not_certify_hardware(self):
        value = self.receipt()
        self.assertEqual(value["schema_version"], 1)
        self.assertEqual(value["kind"], "rdma_saved_comparison_import_receipt")
        self.assertEqual(value["source_authentication"], "not_verified")
        self.assertEqual(value["execution"], "none")
        self.assertEqual(value["inputs"], {"report_sha256": sha(REPORT), "capture_sha256": sha(CAPTURE)})
        self.assertEqual(value["selection"], {"device": "rxe0", "port": 1})
        self.assertEqual(value["observation"]["status"], "match")
        self.assertEqual(value["observation"]["capture_attribution"], "not_present")
        self.assertFalse(value["observation"]["physical_device_verified"])
        self.assertFalse(value["observation"]["throughput_measured"])
        self.assertNotIn("2.5 Gb/sec", json.dumps(value))

    def test_no_saved_rate_is_not_comparable(self):
        capture = json.loads(CAPTURE)
        capture["rate"] = None
        obs = self.receipt(json.dumps(capture).encode())["observation"]
        self.assertEqual(obs["status"], "not_comparable")
        self.assertEqual(obs["attribute_comparisons"]["rate"], "not_comparable")
        capture["state"] = "1: DOWN"
        self.assertEqual(self.receipt(json.dumps(capture).encode())["observation"]["status"], "different")

    def test_rejects_swapped_digests_wrong_selection_and_tampered_input(self):
        for port, raw, rd, cd in (
            (2, CAPTURE, sha(REPORT), sha(CAPTURE)),
            (1, CAPTURE, sha(CAPTURE), sha(REPORT)),
            (1, CAPTURE + b" ", sha(REPORT), sha(CAPTURE)),
        ):
            with self.subTest(port=port, raw=raw, rd=rd, cd=cd), self.assertRaises(ValueError):
                make_receipt(REPORT, raw, "rxe0", port, rd, cd)

    def test_catalog_vectors_reproduce_exact_receipts(self):
        catalog = json.loads((FIX / "rdma-import/catalog.json").read_bytes())
        self.assertEqual(catalog["kind"], "synthetic_rdma_import_vectors")
        self.assertEqual(catalog["schema_version"], 1)
        self.assertEqual(catalog["report_sha256"], sha(REPORT))
        self.assertEqual(catalog["selection"], {"device": "rxe0", "port": 1})
        for name, expected in (("match", "match"), ("different", "different"), ("missing", "not_comparable")):
            with self.subTest(vector=name):
                row = catalog["vectors"][name]
                capture = (FIX / row["capture"]).read_bytes()
                receipt = (FIX / row["receipt"]).read_bytes()
                self.assertEqual(sha(capture), row["capture_sha256"])
                self.assertEqual(sha(receipt), row["receipt_sha256"])
                actual = self.receipt(capture)
                self.assertEqual(actual["observation"]["status"], expected)
                self.assertEqual(row["expected_status"], expected)
                self.assertEqual((json.dumps(actual, sort_keys=True, indent=2) + "\n").encode(), receipt)
