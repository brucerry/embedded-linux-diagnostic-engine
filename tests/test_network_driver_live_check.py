from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_driver_live import verify  # noqa: E402


class NetworkDriverLiveCheck(unittest.TestCase):
    def setUp(self):
        self.base = dict(schema_version=1, kind="linux_network_driver_info", interface="eth0.1",
                         scope="driver_reported_labels_only", state_change="none")
        self.row = dict(self.base, status="observed", driver={"status": "observed", "value": "igc"},
                        driver_version={"status": "observed", "value": "6.8.0"},
                        firmware_label={"status": "unavailable"}, pci_bdf={"status": "not_pcie_bdf"})

    def checked(self, row, name="eth0.1", digest=None):
        raw = json.dumps(row).encode()
        return verify(raw, name, digest or sha256(raw).hexdigest())

    def test_optional_observations_and_withheld_results(self):
        self.assertFalse(self.checked(self.row)["host_sampled"])
        self.assertEqual(self.checked(self.row)["result"]["firmware_label"]["status"], "unavailable")
        self.assertEqual(self.checked(dict(self.base, status="changed"))["result"], {"status": "changed"})

    def test_refuses_unbound_or_unexpected_observations(self):
        for patch in ({"schema_version": True}, {"status": "changed"}, {"scope": "firmware_verified"},
                      {"firmware_label": {"status": "observed", "value": "n/a"}},
                      {"driver": {"status": "observed", "value": "a" * 32}},
                      {"driver_version": {"status": "not_pcie_bdf"}},
                      {"pci_bdf": {"status": "observed", "value": "0000:00:20.0"}},
                      {"pci_bdf": {"status": "not_pcie_bdf", "value": "other-bus"}}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.checked({**self.row, **patch})
        for name, digest in (("eth0", None), ("../eth0", None), ("eth0.1", "0" * 64)):
            with self.subTest(name=name, digest=digest), self.assertRaises(ValueError):
                self.checked(self.row, name, digest)
