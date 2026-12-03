import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from check_ipmi_inventory import verify  # noqa: E402

REPORT = dict(schema_version=1, kind="ipmi_class_inventory",
              scope="sysfs_class_registrations_only", status="observed",
              interface_labels=["ipmi2", "ipmi11"], bmc_health="not_assessed",
              device_opened=False, commands_sent=False)


def receipt(**overrides):
    raw = json.dumps({**REPORT, **overrides}).encode()
    return verify(raw, hashlib.sha256(raw).hexdigest())


class CheckIpmiInventory(unittest.TestCase):
    def test_observed_present_empty_and_withheld(self):
        self.assertEqual(receipt()["result"]["interface_labels"], ["ipmi2", "ipmi11"])
        self.assertEqual(receipt(interface_labels=[])["result"]["interface_labels"], [])
        for status in ("unavailable", "inaccessible", "invalid", "changed", "limit_exceeded"):
            with self.subTest(status=status):
                self.assertEqual(receipt(status=status, interface_labels=None)["result"],
                                 {"status": status, "interface_labels": None})
        self.assertFalse(receipt()["host_sampled"])

    def test_refuses_wrong_claims_and_labels_even_with_valid_digest(self):
        for override in (
            dict(schema_version=True), dict(device_opened=0), dict(commands_sent=True),
            dict(bmc_health="healthy"), dict(extra="not an input"), dict(status="maybe"),
            dict(status="unavailable"), dict(interface_labels=None),
            dict(interface_labels=["ipmi2", "ipmi2"]), dict(interface_labels=["ipmi11", "ipmi2"]),
            dict(interface_labels=["ipmi01"]), dict(interface_labels=["ipmi2147483648"]),
            dict(interface_labels=["ipmi١"]), dict(interface_labels=[True]),
            dict(interface_labels=[f"ipmi{x}" for x in range(129)]),
        ):
            with self.subTest(override=override), self.assertRaises(ValueError):
                receipt(**override)

    def test_digest_duplicate_unknown_and_invalid_inputs(self):
        raw = json.dumps(REPORT).encode()
        digest = hashlib.sha256(raw).hexdigest()
        duplicate = b'{"status":"observed",' + raw[1:]
        with self.assertRaises(ValueError):
            verify(raw + b" ", digest)
        for bad in (duplicate, b"", b"[]", b"\xff", raw + b" " * 4096):
            with self.subTest(length=len(bad)), self.assertRaises(ValueError):
                verify(bad, hashlib.sha256(bad).hexdigest())

    def test_cli_rejects_unsafe_paths_without_output(self):
        raw = json.dumps(REPORT).encode()
        digest = hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            good, symlink, fifo = [folder / x for x in ("good", "link", "fifo")]
            good.write_bytes(raw)
            symlink.symlink_to(good)
            os.mkfifo(fifo)
            for path in (good, folder, symlink, fifo, folder / "absent"):
                result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "check_ipmi_inventory.py"),
                                         "--report", str(path), "--expected-sha256", digest],
                                        capture_output=True, timeout=5)
                with self.subTest(path=path):
                    if path == good:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(json.loads(result.stdout)["report_sha256"], digest)
                    else:
                        self.assertEqual(result.returncode, 1)
                        self.assertFalse(result.stdout)
