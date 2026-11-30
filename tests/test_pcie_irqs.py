import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_pcie_irqs import verify


DEVICE = "0000:01:00.0"


def fixture():
    return {"schema_version": 1, "kind": "linux_pci_irq_labels", "device": DEVICE,
            "scope": "explicit_pci_function_only", "result": {
                "status": "observed", "kernel_irq_label": {"status": "not_reported"},
                "msi_vectors": {"status": "observed", "vectors": [
                    {"irq": 72, "mode": "msi"}, {"irq": 180, "mode": "msix"}]}}}


def check(doc, device=DEVICE):
    raw = json.dumps(doc).encode()
    return verify(raw, device, hashlib.sha256(raw).hexdigest())


class PcieIrqEvidence(unittest.TestCase):
    def test_live_label_is_not_inferred(self):
        doc = fixture()
        self.assertEqual(check(doc)["result"], doc["result"])
        for val in ({"status": "unavailable"}, {"status": "observed", "vectors": []}):
            doc["result"]["msi_vectors"] = val
            self.assertEqual(check(doc)["result"]["msi_vectors"], val)

    def test_rejects_wrong_mode_order_and_irq(self):
        for val in ({"irq": 0, "mode": "msix"}, {"irq": 72, "mode": "msix"},
                    {"irq": 100, "mode": "other"}, {"irq": True, "mode": "msi"}):
            doc = fixture()
            doc["result"]["msi_vectors"]["vectors"][1] = val
            with self.assertRaisesRegex(ValueError, "invalid or unsorted"):
                check(doc)

    def test_exact_source_selection_and_withheld(self):
        with self.assertRaisesRegex(ValueError, "selection"):
            check(fixture(), "0000:02:00.0")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            verify(json.dumps(fixture()).encode(), DEVICE, "f" * 64)
        doc = fixture()
        doc["result"] = {"status": "changed"}
        self.assertEqual(check(doc)["result"], doc["result"])
        doc["result"]["msi_vectors"] = {}
        with self.assertRaisesRegex(ValueError, "PCI IRQ refusal"):
            check(doc)
