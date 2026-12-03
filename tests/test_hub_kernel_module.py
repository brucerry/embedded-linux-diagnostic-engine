import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from plan_hub_kernel_module import verify  # noqa: E402

CAPS = {"capabilities_schema_version": 1, "os_target": "linux", "contracts": {
    "passive_kernel_module_labels": {"schema": 1, "scope": "explicit_module_only"}}}
REPORT = {"schema_version": 1, "kind": "kernel_module_labels", "module": "xhci_pci",
          "status": "observed", "version": {"status": "unavailable"},
          "source_checksum": {"status": "observed", "value": "AB1234"}}


def payload(value):
    result = json.dumps(value).encode()
    return result, hashlib.sha256(result).hexdigest()


class SavedModuleCard(unittest.TestCase):
    def test_preserves_labels_without_identity_assertion(self):
        result = verify(*payload(CAPS), *payload(REPORT), "xhci_pci")
        self.assertEqual(result["evidence"]["labels"]["version"], {"status": "unavailable"})
        self.assertEqual(result["evidence"]["labels"]["source_checksum"]["value"], "AB1234")
        self.assertEqual(result["moduleBinaryIdentity"], "not_verified")
        self.assertEqual(result["deviceFirmware"], "not_assessed")
        self.assertFalse(result["canExecute"])
        self.assertNotIn("argv", result)

    def test_requires_pinned_contract_report_and_module(self):
        for caps, report, module in (({**CAPS, "contracts": {}}, REPORT, "xhci_pci"),
                                    ({**CAPS, "os_target": "windows"}, REPORT, "xhci_pci"),
                                    (CAPS, REPORT, "other"),
                                    (CAPS, {**REPORT, "status": "unavailable"}, "xhci_pci")):
            with self.subTest(module=module), self.assertRaises(ValueError):
                verify(*payload(caps), *payload(report), module)
        raw, digest = payload(REPORT)
        with self.assertRaises(ValueError):
            verify(*payload(CAPS), raw + b" ", digest, "xhci_pci")
