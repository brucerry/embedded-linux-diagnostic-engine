import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_kernel_module_evidence import verify


def report(**extra):
    return {"schema_version": 1, "kind": "kernel_module_labels",
            "module": "xhci_pci", "status": "observed", **extra}


def check(value, module="xhci_pci", digest=None):
    raw = json.dumps(value).encode()
    return verify(raw, module, digest or hashlib.sha256(raw).hexdigest())


class KernelModuleEvidence(unittest.TestCase):
    def test_preserves_optional_fields_and_limitations(self):
        r = check(report(version={"status": "unavailable"},
                         source_checksum={"status": "observed", "value": "0AbE"}))
        self.assertEqual(r["fields"]["version"], {"status": "unavailable"})
        self.assertEqual(r["fields"]["source_checksum"]["value"], "0AbE")
        self.assertEqual(r["module_binary_identity"], "not_verified")
        self.assertEqual(r["device_firmware"], "not_assessed")

    def test_stale_changed_or_tampered_reports_are_never_observed(self):
        self.assertEqual(check(report(status="changed"))["fields"], {})
        bad = report(version={"status": "unavailable", "value": "0"},
                     source_checksum={"status": "observed", "value": "0AbE"})
        with self.assertRaises(ValueError):
            check(bad)
        for module, digest in (("../xhci_pci", None), ("ata_piix", None), ("xhci_pci", "0" * 64)):
            with self.subTest(module=module, digest=digest), self.assertRaises(ValueError):
                check(report(status="unavailable"), module, digest)
        with self.assertRaises(ValueError):
            check(report(version={"status": "unavailable"},
                         source_checksum={"status": "observed", "value": "z!"}))
