import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "summarize_network_topology.py"


class NetworkTopologyTest(unittest.TestCase):
    def invoke(self, selected="eth0", queue_iface="eth0", pci_iface="eth0", mismatch=False):
        common = dict(schema_version=1)
        queues = dict(common, kind="network_queue_topology", interface=queue_iface,
                      status="observed", rx_queue_ids=[0, 2], tx_queue_ids=[0])
        pci = dict(common, kind="network_pci_device", interface=pci_iface, status="unavailable")
        with tempfile.TemporaryDirectory() as work:
            args = []
            for name, flag, payload in (("queues", "queue", queues), ("pci-device", "pci", pci)):
                path = Path(work) / (name + ".json")
                raw = json.dumps(payload).encode("utf-8")
                path.write_bytes(raw)
                digest = hashlib.sha256(raw).hexdigest()
                args.extend(("--" + name, str(path), "--" + flag + "-sha256",
                             "0" * 64 if mismatch and flag == "pci" else digest))
            return subprocess.run([sys.executable, "-B", str(SCRIPT), "--interface", selected, *args],
                                  check=False, capture_output=True, text=True)

    def test_groups_without_identity_or_treating_missing_as_zero(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["queues"]["rx_queue_ids"], [0, 2])
        self.assertEqual(receipt["pci_device"]["status"], "unavailable")
        self.assertNotIn("pci_bdf", receipt["pci_device"])
        self.assertEqual(receipt["association"], "interface_label_only")
        self.assertEqual(receipt["target_continuity"], "not_assessed")
        self.assertFalse(receipt["device_sampled"])

    def test_rejects_swapped_interface_and_changed_bytes_without_partial_result(self):
        for args in (dict(queue_iface="eth1"), dict(pci_iface="eth1"), dict(mismatch=True)):
            with self.subTest(args=args):
                result = self.invoke(**args)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
