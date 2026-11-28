import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_accelerator_interfaces import verify


class RegistrationTest(unittest.TestCase):
    def setUp(self):
        self.available = {"status": "observed", "scan_capped": False, "unresolved_entries": 0,
                          "registrations": []}
        self.unavailable = dict(self.available, status="unavailable", unresolved_entries=None)
        self.row = {"name": "renderD128", "parent_status": "observed", "pci_function": "0000:01:00.0"}
        self.doc = {"schema_version": 1, "kind": "linux_accelerator_interface_registration",
                    "runtime_probe": "not_performed", "drm_render": self.available,
                    "compute_accel": self.unavailable}

    def check(self):
        raw = json.dumps(self.doc).encode()
        return verify(raw, hashlib.sha256(raw).hexdigest())

    def test_missing_differs_from_empty(self):
        result = self.check()
        self.assertEqual(result["drm_render"]["unresolved_entries"], 0)
        self.assertIsNone(result["compute_accel"]["unresolved_entries"])
        self.assertEqual(result["health"], "not_assessed")

    def test_pci_and_platform_parents(self):
        self.available["registrations"] = [self.row, dict(self.row, name="renderD129", pci_function=None)]
        self.assertEqual(self.check()["drm_render"]["pci_associated_count"], 1)

    def test_unobserved_parent_and_duplicate_registration_refused(self):
        self.available["registrations"] = [dict(self.row, parent_status="changed")]
        with self.assertRaises(ValueError):
            self.check()
        self.available["registrations"] = [self.row, self.row]
        with self.assertRaises(ValueError):
            self.check()

    def test_partial_and_runtime_boundaries(self):
        self.available.update(status="partial", unresolved_entries=1)
        self.assertEqual(self.check()["drm_render"]["status"], "partial")
        self.available.update(status="observed")
        with self.assertRaises(ValueError):
            self.check()
        self.available.update(status="partial")
        self.doc["runtime_probe"] = "passed"
        with self.assertRaises(ValueError):
            self.check()
