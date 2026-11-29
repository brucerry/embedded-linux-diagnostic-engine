import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from correlate_accelerator_pci import correlate
from test_nvidia_capture_evidence import fixture


class CorrelationTest(unittest.TestCase):
    bdf = "0000:01:00.0"

    def setUp(self):
        empty = dict(status="observed", scan_capped=False, unresolved_entries=0, registrations=[])
        self.interfaces = dict(schema_version=1, kind="linux_accelerator_interface_registration",
                               runtime_probe="not_performed", compute_accel=dict(empty), drm_render=dict(empty))
        self.interfaces["drm_render"]["registrations"] = [
            dict(name="renderD128", parent_status="observed", pci_function=self.bdf)]
        self.inventory = dict(schema_version=1, kind="pci_accelerator_inventory",
                              runtime_probe="not_performed", status="observed", scan_capped=False,
                              unresolved_entries=0, candidates=[
                                  dict(bdf=self.bdf, kind="display_controller", vendor={}, device={},
                                       driver_binding={}, **{"class": "030000"})])

    def run_check(self, *nvidia):
        a, b = (json.dumps(x).encode() for x in (self.inventory, self.interfaces))
        return correlate(a, hashlib.sha256(a).hexdigest(), b, hashlib.sha256(b).hexdigest(), self.bdf, *nvidia)

    def test_matching_address_not_health_or_simultaneity(self):
        r = self.run_check()
        self.assertEqual(r["relationship"], "address_listed_in_both")
        self.assertEqual(r["same_instant"], "not_established")
        self.assertEqual(r["health"], "not_assessed")

    def test_nonpci_relation_vs_partial(self):
        self.interfaces["drm_render"]["registrations"][0]["pci_function"] = None
        self.assertEqual(self.run_check()["relationship"], "not_listed_in_both")
        self.inventory.update(status="partial", unresolved_entries=1)
        self.assertEqual(self.run_check()["relationship"], "insufficient_scan_coverage")

    def test_withheld_parent_is_not_negative_evidence(self):
        row = self.interfaces["drm_render"]["registrations"][0]
        row["pci_function"] = None
        for status in ("unavailable", "inaccessible", "invalid", "changed"):
            with self.subTest(status=status):
                row["parent_status"] = status
                result = self.run_check()
                self.assertEqual(result["registration_scan_status"]["drm_render"], "observed")
                self.assertEqual(result["relationship"], "insufficient_scan_coverage")
        self.interfaces["compute_accel"]["registrations"] = [
            dict(name="accel0", parent_status="observed", pci_function=self.bdf)]
        self.assertEqual(self.run_check()["relationship"], "address_listed_in_both")

    def test_duplicate_inventory_refused(self):
        self.inventory["candidates"] *= 2
        with self.assertRaises(ValueError):
            self.run_check()

    def test_nvidia_capture_requires_selected_vendor_address_and_digest(self):
        selected = self.inventory["candidates"][0]
        selected["vendor"] = {"status": "observed", "value": "10de"}
        capture = json.dumps({**fixture(), "bdf": self.bdf}).encode()
        digest = hashlib.sha256(capture).hexdigest()
        r = self.run_check(capture, digest)
        self.assertEqual(r["nvidia_capture"]["relationship"], "same_bdf_and_inventory_vendor")
        self.assertEqual(r["nvidia_capture"]["hardware_authenticity"], "not_verified")
        self.assertEqual(r["nvidia_capture"]["same_driver_load"], "not_established")
        self.assertEqual(r["health"], "not_assessed")
        with self.assertRaisesRegex(ValueError, "selected PCI|expected SHA-256"):
            self.run_check(capture + b" ", digest)
        with self.assertRaisesRegex(ValueError, "together"):
            self.run_check(capture)
        wrong = json.dumps({**fixture(), "bdf": "0000:02:00.0"}).encode()
        with self.assertRaisesRegex(ValueError, "expected selection"):
            self.run_check(wrong, hashlib.sha256(wrong).hexdigest())
        for vendor in ({"status": "observed", "value": "8086"}, {"status": "unavailable"}):
            selected["vendor"] = vendor
            with self.assertRaisesRegex(ValueError, "NVIDIA vendor ID"):
                self.run_check(capture, digest)
