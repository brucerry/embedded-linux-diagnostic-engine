import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_driver_binding import verify


class BindingTest(unittest.TestCase):
    base = dict(schema_version=1, kind="network_driver_binding", interface="eth0")

    def raw(self, data):
        return json.dumps(self.base | data).encode()

    def parse(self, raw):
        return verify(raw, "eth0", hashlib.sha256(raw).hexdigest())

    def test_observed_binding_and_optional_module(self):
        for module in ({"status": "observed", "value": "e1000e"}, {"status": "unavailable"}):
            binding = dict(status="bound", driver="e1000e", module=module)
            result = self.parse(self.raw(dict(status="observed", bus="pci", driver_binding=binding)))
            self.assertEqual(result["driver_binding"], binding)
            self.assertFalse(result["device_sampled"])
            self.assertEqual(result["firmware"], "not_assessed")

    def test_no_device_and_unbound(self):
        self.assertNotIn("driver_binding", self.parse(self.raw(dict(status="no_backing_device"))))
        binding = {"status": "unbound"}
        self.assertEqual(self.parse(self.raw(dict(status="observed", bus="sdio",
                                                  driver_binding=binding)))["driver_binding"], binding)

    def test_inconsistent_evidence(self):
        for fields in ({"status": "changed", "bus": "pci"},
                       {"status": "observed", "bus": "unknown", "driver_binding": {"status": "unbound"}},
                       {"status": "observed", "bus": "pci", "driver_binding": {"status": "bound"}},
                       {"status": "observed", "bus": "pci", "driver_binding":
                        {"status": "bound", "driver": "../driver", "module": {"status": "unavailable"}}},
                       {"status": "unavailable", "schema_version": True}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.parse(self.raw(fields))

    def test_mismatched_selection_and_duplicate_key(self):
        raw = self.raw(dict(status="unavailable"))
        with self.assertRaises(ValueError):
            verify(raw, "eth0", "0" * 64)
        with self.assertRaises(ValueError):
            verify(raw, "eth1", hashlib.sha256(raw).hexdigest())
        with self.assertRaises(ValueError):
            self.parse(raw[:-1] + b', "status": "unavailable"}')
