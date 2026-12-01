import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compare_pcie_iommu import compare


BDF = "0000:01:00.0"


def report(result, device=BDF):
    raw = json.dumps(dict(schema_version=1, kind="linux_pci_iommu_membership",
                          device=device, scope="one_kernel_group", result=result)).encode()
    return raw, hashlib.sha256(raw).hexdigest()


def observed(group, members, other=0):
    return dict(status="observed", group=group, pci_members=members, other_members=other)


class IommuComparisonTest(unittest.TestCase):
    def test_membership_and_numeric_group_are_separate(self):
        a = report(observed(0, [BDF, "0000:01:00.1"], 1))
        b = report(observed(7, [BDF, "0000:02:00.0"], 1))
        out = compare(*a, *b, BDF)
        self.assertEqual(out["added_pci_members"], ["0000:02:00.0"])
        self.assertEqual(out["removed_pci_members"], ["0000:01:00.1"])
        self.assertEqual((out["before_group"], out["after_group"]), (0, 7))
        self.assertEqual(out["boot_continuity"], "not_verified")
        self.assertEqual(out["dma_isolation"], "not_assessed")

    def test_same_members_different_group(self):
        a = report(observed(0, [BDF]))
        b = report(observed(1, [BDF]))
        out = compare(*a, *b, BDF)
        self.assertEqual(out["status"], "compared")
        self.assertEqual(out["removed_pci_members"], [])
        self.assertEqual(out["added_pci_members"], [])

    def test_missing_or_inconsistent_is_not_empty_census(self):
        a = report(observed(0, [BDF]))
        for status in ("unavailable", "changed", "inaccessible", "invalid", "limit_exceeded"):
            out = compare(*a, *report(dict(status=status)), BDF)
            self.assertEqual(out["status"], "not_comparable")
            self.assertEqual(out["after_status"], status)
            self.assertNotIn("removed_pci_members", out)

    def test_digest_mismatch_or_different_bdf_rejected(self):
        a = report(observed(0, [BDF]))
        b = report(observed(0, ["0000:01:00.1"]), "0000:01:00.1")
        with self.assertRaises(ValueError):
            compare(*a, *b, BDF)
        with self.assertRaises(ValueError):
            compare(*a, a[0], "0"*64, BDF)
