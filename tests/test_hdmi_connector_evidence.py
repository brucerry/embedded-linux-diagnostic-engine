import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_hdmi_connector import verify

CONNECTOR = "card1-HDMI-A-1"


def record(**values):
    return json.dumps(dict(schema_version=1, kind="hdmi_connector_observation",
                           connector=CONNECTOR, scope="selected_drm_attributes_only",
                           **values)).encode()


def check(raw, name=CONNECTOR, digest=None):
    return verify(raw, name, hashlib.sha256(raw).hexdigest() if digest is None else digest)


class HdmiConnectorTest(unittest.TestCase):
    def test_disconnected_and_unavailable_are_distinct(self):
        selected = check(record(status="observed", connection="disconnected", encoder="disabled",
                                advertised_modes=[], active_timing="not_assessed"))
        unavailable = check(record(status="unavailable"))
        self.assertEqual(selected["observation"]["advertised_modes"], [])
        self.assertIsNone(unavailable["observation"])
        self.assertEqual(selected["active_timing"], "not_assessed")
        self.assertFalse(selected["device_sampled"])

    def test_rejects_wrong_selection_altered_bytes_and_misleading_fields(self):
        raw = record(status="unavailable")
        with self.assertRaisesRegex(ValueError, "selected HDMI connector"):
            check(raw, "card2-HDMI-A-1")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            check(raw + b" ", digest=hashlib.sha256(raw).hexdigest())
        with self.assertRaisesRegex(ValueError, "unexpected HDMI"):
            check(record(status="unavailable", advertised_modes=[]))
        for modes in (["\x1b"], [""], ["mode"] * 65, [{"name": "test"}]):
            with self.assertRaisesRegex(ValueError, "observed fields"):
                check(record(status="observed", connection="connected", encoder="enabled",
                             advertised_modes=modes, active_timing="not_assessed"))
