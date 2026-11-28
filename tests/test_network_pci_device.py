import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_pci_device import verify


class DeviceEvidenceTest(unittest.TestCase):
    base = dict(schema_version=1, kind="network_pci_device", interface="eth0")

    def raw(self, data):
        return json.dumps(self.base | data).encode()

    def parse(self, raw):
        return verify(raw, "eth0", hashlib.sha256(raw).hexdigest())

    def test_observed_and_withheld(self):
        observed = self.parse(self.raw(dict(status="observed", pci_bdf="0000:00:1f.7")))
        self.assertEqual(observed["pci_bdf"], "0000:00:1f.7")
        self.assertFalse(observed["device_sampled"])
        self.assertEqual(observed["link_health"], "not_assessed")
        for state in ("not_pci", "no_backing_device", "unavailable", "changed"):
            self.assertNotIn("pci_bdf", self.parse(self.raw(dict(status=state))))

    def test_noncanonical_or_unsupported(self):
        for fields in ({"status": "observed", "pci_bdf": "0000:00:20.0"},
                       {"status": "observed", "pci_bdf": "0000:0A:1a.7"},
                       {"status": "observed", "pci_bdf": "0000:01:00.8"},
                       {"status": "observed", "pci_bdf": "0000:01:00.0", "bus": "pci"},
                       {"status": "changed", "pci_bdf": "0000:01:00.0"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.parse(self.raw(fields))

    def test_mismatched_selector_or_digest(self):
        raw = self.raw(dict(status="not_pci"))
        with self.assertRaises(ValueError):
            verify(raw, "eth1", hashlib.sha256(raw).hexdigest())
        with self.assertRaises(ValueError):
            verify(raw, "eth0", "0" * 64)
