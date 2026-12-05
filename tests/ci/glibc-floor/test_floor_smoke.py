import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from floor_smoke import argv, receipt, NAME, IMAGE

sha="1"*64
data={"contracts":{str(i):{} for i in range(94)},"architecture":"x86_64","os_target":"linux",
      "capabilities_schema_version":1,"hardware_availability":"not_checked"}
def read(version="2.34",**updates):
    return receipt(("glibc "+version+"\n"+json.dumps(data|updates)).encode(),sha)
class Floor(unittest.TestCase):
    def test_receipt_narrow(self):
        r=read()
        self.assertEqual(r["image"],IMAGE)
        self.assertEqual(r["contracts"],94)
        self.assertFalse(r["releaseAcceptance"])
    def test_fail_closed_version_architecture_hardware(self):
        for version,kwargs in [("2.35",{}),("2.34",{"architecture":"aarch64"}),
              ("2.34",{"contracts":{}}),("2.34",{"hardware_availability":"available"})]:
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError): read(version,**kwargs)
    def test_bound(self):
        with self.assertRaises(ValueError): receipt(b"a"*300000,sha)
    def test_safe_argv(self):
        with tempfile.TemporaryDirectory() as raw:
            p=Path(raw)/NAME;p.write_bytes(b"fixture")
            digest=hashlib.sha256(p.read_bytes()).hexdigest()
            a=argv(p,digest,"eld-floor-123456789abc")
            for flag in ("--pull=never","--network=none","--read-only","--cap-drop=ALL","--user=65534:65534",IMAGE):
                self.assertIn(flag,a)
            self.assertNotIn("--privileged",a)
            self.assertEqual(a[:5],["docker","run","--rm","--name","eld-floor-123456789abc"])
            with self.assertRaises(ValueError):argv(p,digest,"some-existing-container")
            with self.assertRaises(ValueError):argv(p,sha,"eld-floor-123456789abc")
if __name__=="__main__":
    unittest.main()
