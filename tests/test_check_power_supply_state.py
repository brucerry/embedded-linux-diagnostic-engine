from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from check_power_supply_state import verify  # noqa: E402

BASE = dict(schema_version=1, kind="linux_power_supply_presence", supply="test-usb",
            scope="selected_sysfs_status_only", sample_relation="separate_reads",
            state_change="none", status="supply_observed")


def observed(value):
    return dict(status="observed", value=value)


ROW = dict(BASE, type=observed("USB_PD_PPS"), online_code=observed(2), present=observed(False))


def check(row, supply="test-usb"):
    payload = json.dumps(row).encode()
    return verify(payload, supply, sha256(payload).hexdigest())


class CheckPowerSupplyState(unittest.TestCase):
    def test_keeps_observed_zero_false_and_missing_distinct(self):
        r = check(ROW)
        self.assertFalse(r["host_sampled"])
        self.assertIs(r["result"]["present"]["value"], False)
        self.assertEqual(r["result"]["online_code"]["value"], 2)
        changed = {**ROW, "online_code": observed(0), "present": {"status": "unavailable"}}
        self.assertEqual(check(changed)["result"]["online_code"]["value"], 0)
        self.assertNotIn("value", check(changed)["result"]["present"])
        self.assertEqual(check(dict(BASE, status="changed"))["result"], {"status": "changed"})

    def test_refuses_different_supply_bad_types_and_scope(self):
        with self.assertRaises(ValueError):
            check(ROW, "some-other-supply")
        for edits in (dict(online_code=observed(True)), dict(present=observed(0)),
                      dict(online_code=observed(3)), dict(type=observed("Unsafe\nfield")),
                      dict(present={"status": "unavailable", "value": False}),
                      dict(state_change="write"), dict(extra=False), dict(schema_version=True)):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                check({**ROW, **edits})

    def test_cli_refuses_changed_bytes_and_nonregular_input(self):
        payload = json.dumps(ROW).encode()
        digest = sha256(payload).hexdigest()
        with TemporaryDirectory() as dirname:
            root = Path(dirname)
            good, changed, alias, fifo = (root / key for key in ("good", "changed", "alias", "fifo"))
            good.write_bytes(payload)
            changed.write_bytes(payload + b" ")
            alias.symlink_to(good)
            os.mkfifo(fifo)
            for target in (good, changed, alias, fifo):
                p = subprocess.run([sys.executable, "-B", str(SCRIPTS / "check_power_supply_state.py"),
                                    "--report", str(target), "--supply", "test-usb",
                                    "--expected-sha256", digest], capture_output=True, timeout=5)
                with self.subTest(target=target):
                    if target == good:
                        self.assertEqual(p.returncode, 0, p.stderr)
                        self.assertEqual(json.loads(p.stdout)["report_sha256"], digest)
                    else:
                        self.assertEqual(p.returncode, 1)
                        self.assertFalse(p.stdout)
