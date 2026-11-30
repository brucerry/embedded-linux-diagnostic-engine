import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from plan_hub_block_window import CONTRACT, plan  # noqa: E402


def capability(**overrides):
    return {"os_target": "linux", "capabilities_schema_version": 1,
            "contracts": {"passive_block_io_window": dict(CONTRACT, **overrides)}}


class BlockWindowPlanTests(unittest.TestCase):
    def test_preview_does_not_claim_device_access(self):
        result = plan(capability(), "nvme0n1", 250)
        self.assertEqual(result["argv"], ["storage", "block-window", "--device",
                                          "nvme0n1", "--sample-ms", "250"])
        self.assertEqual(result["execution"], "none")
        self.assertEqual(result["hardware_availability"], "not_checked")
        self.assertFalse(result["throughput_measured"])
        self.assertEqual(result["capture"]["max_bytes"], 4096)
        self.assertEqual(result["offline_checker"]["sample_ms"], 250)

    def test_excludes_unrecognized_contracts_and_selections(self):
        for caps, device, ms in (
            (capability(schema=True), "sda", 1),
            (capability(maximum_wait_ms=2001), "sda", 1),
            (capability(identity="name"), "sda", 1),
            (capability(extra=False), "sda", 1),
            ({}, "sda", 1), (capability(), "/dev/sda", 1),
            (capability(), "sda", 0), (capability(), "sda", 2001),
            (capability(), "sda", True),
        ):
            with self.subTest(caps=caps, device=device, ms=ms), self.assertRaises(ValueError):
                plan(caps, device, ms)

    def test_cli_requires_exact_capabilities_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "caps.json"
            raw = json.dumps(capability()).encode()
            path.write_bytes(raw)
            argv = [sys.executable, "-B", str(ROOT / "scripts/plan_hub_block_window.py"),
                    "--capabilities", str(path), "--device", "mmcblk0", "--sample-ms", "2000",
                    "--capabilities-sha256"]
            good = subprocess.run(argv + [hashlib.sha256(raw).hexdigest()],
                                  capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(good.stdout)["offline_checker"]["device"], "mmcblk0")
            bad = subprocess.run(argv + ["0" * 64], capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertFalse(bad.stdout)
