import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pcie_sriov_evidence import verify

BDF = "0000:01:00.0"


def report(**overrides):
    return {"schema_version": 1, "kind": "pcie_sriov", "device": BDF, "status": "observed",
            "sample_relation": "separate_reads",
            "kernel_vf_limit": {"status": "unavailable"},
            "enabled_vfs": {"status": "observed", "value": 0}, **overrides}


def encoded(value):
    raw = json.dumps(value).encode()
    return raw, hashlib.sha256(raw).hexdigest()


class PcieSriovEvidenceTests(unittest.TestCase):
    def test_zero_is_not_unavailable(self):
        raw, digest = encoded(report())
        result = verify(raw, BDF, digest)
        self.assertEqual(result["counts"]["enabled_vfs"]["value"], 0)
        self.assertEqual(result["counts"]["kernel_vf_limit"], {"status": "unavailable"})
        self.assertFalse(result["device_sampled"])

    def test_independent_identity_and_digest_are_required(self):
        raw, digest = encoded(report())
        for device, sha in [(BDF, "0" * 64), ("0000:01:01.0", digest), (BDF, None)]:
            with self.subTest(device=device, sha=sha), self.assertRaises(ValueError):
                verify(raw, device, sha)

    def test_separate_reads_are_not_an_atomic_snapshot(self):
        raw, digest = encoded(report(kernel_vf_limit={"status": "observed", "value": 0},
                                     enabled_vfs={"status": "observed", "value": 16}))
        self.assertEqual(verify(raw, BDF, digest)["sample_relation"], "separate_reads")

    def test_bad_fields_and_status_are_rejected(self):
        for bad in (report(schema_version=True), report(status="changed"),
                    report(sample_relation="atomic"),
                    report(kernel_vf_limit={"status": "unavailable", "value": 0}),
                    report(enabled_vfs={"status": "observed", "value": 65536}),
                    report(enabled_vfs={"status": "observed", "value": False})):
            raw, digest = encoded(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify(raw, BDF, digest)

    def test_changed_device_has_no_counts(self):
        raw, digest = encoded({"schema_version": 1, "kind": "pcie_sriov",
                               "device": BDF, "status": "changed"})
        self.assertEqual(verify(raw, BDF, digest)["counts"], {})

    def test_duplicates_are_rejected_even_with_matching_digest(self):
        raw, _ = encoded(report())
        raw = raw[:-1] + b', "status": "observed"}'
        with self.assertRaises(ValueError):
            verify(raw, BDF, hashlib.sha256(raw).hexdigest())
