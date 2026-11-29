import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_nvme_controller_evidence import verify


def capture(**fields):
    b = json.dumps({"schema_version": 1, "controller": "nvme0",
                    "smart_sampled": False, **fields}).encode()
    return b, hashlib.sha256(b).hexdigest()


class NVMeEvidenceTest(unittest.TestCase):
    def test_bind_capture_and_controller(self):
        b, digest = capture(status="unavailable")
        r = verify(b, "nvme0", digest)
        self.assertEqual(r["observation"]["status"], "unavailable")
        self.assertEqual(r["drive_health"], "not_assessed")
        for name in ("nvme1", "nvme00", "/dev/nvme0"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify(b, name, digest)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            verify(b + b" ", "nvme0", digest)

    def test_observed_sysfs_only(self):
        b, digest = capture(status="observed", state={"status": "observed", "value": "live"},
                            transport={"status": "observed", "value": "pcie"},
                            model={"status": "unavailable"}, firmware_revision={"status": "invalid"})
        r = verify(b, "nvme0", digest)
        self.assertEqual(r["observation"]["state"]["value"], "live")
        self.assertFalse(r["device_sampled"])
        b, digest = capture(status="unavailable", serial="unexpected")
        with self.assertRaises(ValueError):
            verify(b, "nvme0", digest)
