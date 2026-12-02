import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_network_interface_assignment import verify


class NetworkInterfaceAssignmentEvidenceTest(unittest.TestCase):
    def packet(self):
        return {"schema_version": 1, "kind": "network_interface_assignment",
                "interface": "eth0", "status": "observed", "sample_relation": "separate_reads",
                "name_assignment": {"status": "observed", "value": "kernel_predictable"},
                "address_assignment": {"status": "observed", "value": "permanent"}}

    def invoke(self, data, interface="eth0", digest=None):
        raw = data if type(data) is bytes else json.dumps(data).encode()
        return verify(raw, interface, digest or hashlib.sha256(raw).hexdigest())

    def test_report_has_no_live_or_address_claim(self):
        got = self.invoke(self.packet())
        self.assertEqual(got["address_assignment"]["value"], "permanent")
        self.assertFalse(got["device_sampled"])
        self.assertFalse(got["address_captured"])

    def test_rejects_address_or_crossed_labels(self):
        for field, value in (("name_assignment", "permanent"),
                             ("address_assignment", "kernel_predictable"),
                             ("address_assignment", "02:00:00:00:00:01")):
            p = self.packet()
            p[field]["value"] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.invoke(p)
        p = self.packet()
        p["address"] = "02:00:00:00:00:01"
        with self.assertRaises(ValueError):
            self.invoke(p)

    def test_withheld_or_invalid_values_stay_distinct(self):
        for state in ("unavailable", "inaccessible", "invalid"):
            p = self.packet()
            p["address_assignment"] = {"status": state}
            self.assertEqual(self.invoke(p)["address_assignment"], {"status": state})
            p["address_assignment"]["value"] = "permanent"
            with self.assertRaises(ValueError):
                self.invoke(p)

    def test_digest_interface_and_duplicate_keys(self):
        for iface, digest in (("eth1", None), ("../eth0", None), ("eth0", "0" * 64)):
            with self.subTest(iface=iface, digest=digest), self.assertRaises(ValueError):
                self.invoke(self.packet(), iface, digest)
        with self.assertRaises(ValueError):
            self.invoke(b'{"status":"observed","status":"unavailable"}')


    def test_cli_preserves_unavailable_and_rejects_address_without_echo(self):
        checker = Path(__file__).resolve().parents[1] / "scripts/check_network_interface_assignment.py"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "report.json"

            def invoke(doc, expected_sha=None):
                raw = json.dumps(doc, sort_keys=True).encode()
                path.write_bytes(raw)
                return subprocess.run(
                    [sys.executable, "-B", str(checker), "--report", str(path),
                     "--interface", "eth0", "--expected-sha256",
                     expected_sha or hashlib.sha256(raw).hexdigest()],
                    capture_output=True, check=False, timeout=5,
                )

            packet = self.packet()
            packet["address_assignment"] = {"status": "unavailable"}
            result = invoke(packet)
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)
            self.assertEqual(receipt["address_assignment"], {"status": "unavailable"})
            self.assertFalse(receipt["address_captured"])
            self.assertFalse(receipt["device_sampled"])

            changed = {key: packet[key] for key in ("schema_version", "interface", "kind")}
            changed["status"] = "changed"
            result = invoke(changed)
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)
            self.assertEqual(receipt["status"], "changed")
            self.assertNotIn("address_assignment", receipt)
            self.assertNotIn("name_assignment", receipt)

            fake_address = "02:00:00:00:00:01"
            packet["address"] = fake_address
            result = invoke(packet)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b"")
            self.assertNotIn(fake_address.encode(), result.stderr)
            del packet["address"]
            result = invoke(packet, "0" * 64)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b"")
