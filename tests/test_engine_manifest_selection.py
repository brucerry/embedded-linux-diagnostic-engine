import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from plan_engine_asset import selected_input, selected_manifest


class ManifestSelection(unittest.TestCase):
    def test_exact_selection_and_unbound_parse_have_distinct_markers(self):
        raw = b'{"version":"v0.3.0"}\n'
        digest = hashlib.sha256(raw).hexdigest()
        for wanted, status in ((digest, "matched"), (None, "unbound")):
            manifest, selection = selected_manifest(raw, wanted)
            self.assertEqual(manifest["version"], "v0.3.0")
            self.assertEqual(selection, {"sha256": digest, "digest_selection": status})
        for wrong in ("0" * 64, digest.upper(), digest + "\n", 1):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                selected_manifest(raw, wrong)
        with self.assertRaises(ValueError):
            selected_manifest(raw[:-1], digest)


    def test_staging_facts_digest_is_separate_and_bounded(self):
        raw = b'{"private":true}\n'
        digest = hashlib.sha256(raw).hexdigest()
        data, match = selected_input(raw, digest, 4096, "staging observations")
        self.assertEqual(data, {"private": True})
        self.assertEqual(match["digest_selection"], "matched")
        for wrong, maximum in (("0" * 64, 4096), (digest, len(raw) - 1)):
            with self.assertRaises(ValueError):
                selected_input(raw, wrong, maximum, "staging observations")
