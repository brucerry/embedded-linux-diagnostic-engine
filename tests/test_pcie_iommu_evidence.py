import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pcie_iommu import verify  # noqa: E402


class IommuTest(unittest.TestCase):
    device = "0000:00:14.0"

    def fixture(self):
        return {"schema_version": 1, "kind": "linux_pci_iommu_membership", "device": self.device,
                "scope": "one_kernel_group",
                "result": {"status": "observed", "group": 0, "other_members": 1,
                           "pci_members": [self.device, "0000:00:14.2"]}}

    def verify(self, packet, device=None, digest=None):
        raw = json.dumps(packet).encode()
        return verify(raw, device or self.device, digest or hashlib.sha256(raw).hexdigest())

    def test_valid_group_zero_and_withheld(self):
        packet = self.fixture()
        self.assertEqual(self.verify(packet)["result"], packet["result"])
        self.assertEqual(self.verify(packet)["dma_isolation"], "not_assessed")
        packet["result"] = {"status": "unavailable"}
        self.assertEqual(self.verify(packet)["result"], {"status": "unavailable"})

    def test_group_must_include_exact_selected_device(self):
        with self.assertRaisesRegex(ValueError, "selected"):
            self.verify(self.fixture(), device="0000:00:14.2")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.verify(self.fixture(), digest="0" * 64)
        packet = self.fixture()
        packet["result"]["pci_members"] = ["0000:00:14.2"]
        with self.assertRaisesRegex(ValueError, "missing"):
            self.verify(packet)

    def test_rejects_bad_order_duplicate_or_impossible_census(self):
        for members, other in [(["0000:00:14.2", self.device], 0), ([self.device, self.device], 0),
                               ([self.device], 1024), ([self.device], True), ([1], 0)]:
            packet = self.fixture()
            packet["result"].update(pci_members=members, other_members=other)
            with self.assertRaises(ValueError):
                self.verify(packet)
