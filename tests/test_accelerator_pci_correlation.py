import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from correlate_accelerator_pci import correlate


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

    def run_check(self):
        a, b = (json.dumps(x).encode() for x in (self.inventory, self.interfaces))
        return correlate(a, hashlib.sha256(a).hexdigest(), b, hashlib.sha256(b).hexdigest(), self.bdf)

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

    def test_duplicate_inventory_refused(self):
        self.inventory["candidates"] *= 2
        with self.assertRaises(ValueError):
            self.run_check()
