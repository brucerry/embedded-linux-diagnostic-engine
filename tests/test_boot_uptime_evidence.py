import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_boot_uptime import BASE, LIMIT, verify


class BootUptimeEvidenceTest(unittest.TestCase):
    def capture(self, elapsed, **extra):
        return json.dumps({**BASE, "elapsed": elapsed, **extra}).encode()

    def test_zero_and_withheld_are_separate_and_evidence_is_not_a_reboot_claim(self):
        zero = self.capture({"status": "observed", "value": "0"})
        result = verify(zero, hashlib.sha256(zero).hexdigest())
        self.assertEqual(result["elapsed"], {"status": "observed", "value": "0"})
        self.assertEqual(result["digest_selection"], "matched")
        self.assertEqual(result["boot_continuity"], "not_assessed")
        self.assertFalse(result["device_sampled"])
        for status in ("unavailable", "inaccessible", "invalid"):
            unknown = verify(self.capture({"status": status}))
            self.assertNotIn("value", unknown["elapsed"])
            self.assertEqual(unknown["digest_selection"], "unbound")

    def test_fails_closed_for_extra_fields_invalid_values_and_foreign_digest(self):
        for value in (True, 15, "01", "1.0", "+1", "18446744073709551616", "١"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                verify(self.capture({"status": "observed", "value": value}))
        missing = {"status": "unavailable"}
        captures = [self.capture({**missing, "value": "0"}),
                    self.capture(missing, schema_version=True), self.capture(missing, unit="seconds"),
                    self.capture(missing, boot_id="placeholder"),
                    b'{"unit":"centiseconds",' + self.capture(missing)[1:], b" " * (LIMIT + 1)]
        for raw in captures:
            with self.subTest(raw=raw[:80]), self.assertRaises(ValueError):
                verify(raw)
        with self.assertRaises(ValueError):
            verify(self.capture(missing), "0"*64)
