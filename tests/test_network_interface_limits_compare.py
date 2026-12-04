import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from compare_network_interface_limits import compare


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def observed(n):
    return {"status": "observed", "value": str(n)}


def fixture(mtu=None, queue=None, status="observed", interface="lab0"):
    doc = dict(schema_version=1, kind="network_interface_limits", interface=interface, status=status)
    if status == "observed":
        doc.update(sample_relation="separate_reads", mtu_bytes=mtu, tx_queue_len_packets=queue)
    return json.dumps(doc, sort_keys=True).encode()


class CompareLimits(unittest.TestCase):
    def test_values_and_zero(self):
        a = fixture(observed(1500), observed(0))
        b = fixture(observed(9000), observed(0))
        r = compare(a, b, "lab0", sha(a), sha(b))
        self.assertEqual(r["fields"]["mtu_bytes"]["status"], "changed")
        self.assertEqual(r["fields"]["tx_queue_len_packets"]["status"], "unchanged")
        self.assertEqual(r["same_interface_instance"], "not_verified")
        self.assertEqual(r["path_mtu"], "not_assessed")
        self.assertEqual(r["throughput"], "not_assessed")
        self.assertFalse(r["device_sampled"])

    def test_missing_not_comparable(self):
        a = fixture(observed(1500), observed(0))
        b = fixture(observed(1500), {"status": "unavailable"})
        c = fixture(status="changed")
        fields = compare(a, b, "lab0", sha(a), sha(b))["fields"]
        self.assertEqual(fields["mtu_bytes"]["status"], "unchanged")
        self.assertEqual(fields["tx_queue_len_packets"]["status"], "not_comparable")
        self.assertEqual(fields["tx_queue_len_packets"]["before"], observed(0))
        r = compare(a, c, "lab0", sha(a), sha(c))
        self.assertEqual(r["after_status"], "changed")
        self.assertIsNone(r["fields"]["mtu_bytes"]["after"])
        self.assertEqual(r["fields"]["mtu_bytes"]["status"], "not_comparable")

    def test_selector_and_bytes_bound(self):
        a = fixture(observed(1500), observed(1))
        b = fixture(observed(1500), observed(1), interface="lab1")
        with self.assertRaises(ValueError):
            compare(a, b, "lab0", sha(a), sha(b))
        with self.assertRaises(ValueError):
            compare(a, a + b" ", "lab0", sha(a), sha(a))
        with self.assertRaises(ValueError):
            compare(a, a, "../x", sha(a), sha(a))

    def test_cli_preserves_withheld_identity_and_refuses_invalid_evidence(self):
        before = fixture(observed(1500), observed(0))
        withheld = fixture(status="identity_unavailable")
        contradiction = json.loads(withheld)
        contradiction["mtu_bytes"] = observed(9000)
        duplicate = before.replace(b'"interface":', b'"interface": "old0", "interface":')
        self.assertNotEqual(duplicate, before)
        with tempfile.TemporaryDirectory() as temp:
            a = Path(temp) / "before.json"
            b = Path(temp) / "after.json"
            a.write_bytes(before)

            def run(after_digest):
                return subprocess.run(
                    [sys.executable, "-B", str(ROOT / "scripts/compare_network_interface_limits.py"),
                     "--before", str(a), "--after", str(b), "--interface", "lab0",
                     "--expected-before-sha256", sha(before),
                     "--expected-after-sha256", after_digest],
                    timeout=5, capture_output=True,
                )

            b.write_bytes(withheld)
            result = run(sha(withheld))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b"")
            receipt = json.loads(result.stdout)
            self.assertEqual(receipt["after_status"], "identity_unavailable")
            self.assertEqual(receipt["capture_order"], "caller_supplied")
            self.assertEqual(receipt["after_sha256"], sha(withheld))
            for field, value in (("mtu_bytes", 1500), ("tx_queue_len_packets", 0)):
                self.assertEqual(receipt["fields"][field], {
                    "before": observed(value), "after": None, "status": "not_comparable",
                })

            refusals = (
                (withheld, sha(before)),
                (json.dumps(contradiction).encode(), None),
                (duplicate, None),
                (before.ljust(4097, b" "), None),
                (fixture(observed(2**64), observed(0)), None),
            )
            for raw, expected in refusals:
                with self.subTest(size=len(raw), digest=sha(raw)):
                    b.write_bytes(raw)
                    result = run(expected if expected is not None else sha(raw))
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stdout, b"")
                    self.assertIn(b"Interface limits comparison rejected:", result.stderr)
                    self.assertEqual(a.read_bytes(), before)
                    self.assertEqual(b.read_bytes(), raw)

    def test_cli_does_not_open_symlink_as_report(self):
        raw = fixture(observed(1500), observed(0))
        with tempfile.TemporaryDirectory() as temp:
            a = Path(temp) / "a.json"
            a.write_bytes(raw)
            b = Path(temp) / "b.json"
            b.symlink_to(a)
            q = subprocess.run(
                [sys.executable, "-B", str(ROOT / "scripts/compare_network_interface_limits.py"),
                 "--before", str(a), "--after", str(b), "--interface", "lab0",
                 "--expected-before-sha256", sha(raw), "--expected-after-sha256", sha(raw)],
                timeout=5, capture_output=True,
            )
            self.assertEqual(q.returncode, 1)
            self.assertEqual(q.stdout, b"")


if __name__ == "__main__":
    unittest.main()
