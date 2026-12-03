"""Cross-check the packaged passive power-supply CLI and its offline verifier."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

VERIFIER = Path(__file__).resolve().parents[1] / 'scripts' / 'check_power_supply_state.py'


@unittest.skipUnless(os.environ.get('ELD_ENGINE_POWER_CONTRACT_BIN'), 'exact Engine binary not requested')
class PassivePowerSupplyCLI(unittest.TestCase):
    def setUp(self):
        self.binary = os.environ['ELD_ENGINE_POWER_CONTRACT_BIN']
        self.absent = 'eld-unavailable-' + uuid.uuid4().hex
        self.assertFalse(os.path.lexists(Path('/sys/class/power_supply') / self.absent))

    def invoke(self, *args):
        return subprocess.run([self.binary, 'inventory', 'power-supply', *args],
                              capture_output=True, timeout=3, check=False)

    def test_missing_is_not_a_zero_or_disconnected_value(self):
        result = self.invoke('--supply', self.absent)
        self.assertEqual((result.returncode, result.stderr), (0, b''))
        saved = json.loads(result.stdout)
        self.assertEqual(saved['status'], 'unavailable')
        self.assertTrue({'online_code', 'present', 'type'}.isdisjoint(saved))
        digest = hashlib.sha256(result.stdout).hexdigest()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'power.json'
            path.write_bytes(result.stdout)
            args = [sys.executable, '-B', '-E', '-s', str(VERIFIER),
                    '--report', str(path), '--expected-sha256', digest]
            valid = subprocess.run(args + ['--supply', self.absent], capture_output=True,
                                   timeout=3, check=False)
            self.assertEqual((valid.returncode, valid.stderr), (0, b''))
            out = json.loads(valid.stdout)
            self.assertEqual(out['result'], {'status': 'unavailable'})
            self.assertIs(out['host_sampled'], False)
            self.assertEqual(out['state_change'], 'none')
            wrong = subprocess.run(args + ['--supply', self.absent + 'a'],
                                   capture_output=True, timeout=3, check=False)
            self.assertEqual((wrong.returncode, wrong.stdout), (1, b''))
            self.assertIn(b'differently selected power supply', wrong.stderr)

    def test_reject_extra_args_and_noncanonical_name(self):
        for args in [(), ('--supply', '..'), ('--supply', 'not a supply'),
                     ('--supply', self.absent, '--write')]:
            with self.subTest(args=args):
                result = self.invoke(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b'')
