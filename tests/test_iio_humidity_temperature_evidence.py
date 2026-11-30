import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_iio_humidity_temperature import verify

REPORT = (b'{"schema_version":1,"kind":"iio_humidity_temperature","source":"linux_iio_sysfs",'
          b'"device":"iio:device2","driver_family":"hdc2010","physical_part_verified":false,'
          b'"sample_relation":"separate_reads","temperature_c":42.50,"relative_humidity_pct":50.00}\n')


def digest(b):
    return hashlib.sha256(b).hexdigest()


class Evidence(unittest.TestCase):
    def test_exact_producer_fixture_withholds_physical_claims(self):
        a = verify(REPORT, "iio:device2", digest(REPORT))
        self.assertEqual(a["temperature_c"], "42.50")
        self.assertEqual(a["relative_humidity_pct"], "50.00")
        self.assertFalse(a["physical_part_verified"])
        self.assertFalse(a["device_sampled"])

    def test_reject_bad_sample_origin_and_shape(self):
        for look, value in [(b"42.50", b"126.00"), (b"50.00", b"-1.00"),
                            (b"50.00", b"NaN"), (b"42.50", b'"42.50"'),
                            (b"42.50", b"42.501"), (b"linux_iio_sysfs", b"raw_i2c"),
                            (b"separate_reads", b"atomic"), (b"false", b"true"),
                            (b'"schema_version":1', b'"schema_version":true'),
                            (b'"device":"iio:device2"', b'"device":"iio:device2","device":"iio:device2"')]:
            altered = REPORT.replace(look, value)
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                verify(altered, "iio:device2", digest(altered))

    def test_rounded_bounds_match_producer(self):
        for t, h in [("-40.00", "0.00"), ("125.00", "100.00")]:
            chosen = REPORT.replace(b"42.50", t.encode()).replace(b"50.00", h.encode())
            out = verify(chosen, "iio:device2", digest(chosen))
            self.assertEqual((out["temperature_c"], out["relative_humidity_pct"]), (t, h))

    def test_device_and_digest_are_independent(self):
        for device in ["iio:device0", "iio:device02", "iio:device4294967296"]:
            with self.assertRaises(ValueError):
                verify(REPORT, device, digest(REPORT))
        with self.assertRaises(ValueError):
            verify(REPORT, "iio:device2", "1"*64)

    def test_cli_refuses_symlink_and_reads_exact_file(self):
        with tempfile.TemporaryDirectory() as p:
            real = Path(p, "report.json")
            real.write_bytes(REPORT)
            alias = Path(p, "alias.json")
            alias.symlink_to(real)
            script = Path(__file__).resolve().parents[1]/"scripts/check_iio_humidity_temperature.py"
            def run(path):
                return subprocess.run([sys.executable, "-B", str(script), "--report", str(path),
                    "--device", "iio:device2", "--expected-sha256", digest(REPORT)],
                    capture_output=True)
            self.assertEqual(run(real).returncode, 0)
            a = run(alias)
            self.assertNotEqual(a.returncode, 0)
            self.assertFalse(a.stdout)
