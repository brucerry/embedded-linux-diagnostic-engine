import json,unittest
from receipt import value,SOURCE,TREE
A={"architecture":"aarch64","os_target":"linux","hardware_availability":"not_checked",
   "capabilities_schema_version":1,"contracts":{str(i):{} for i in range(94)}}
class Scope(unittest.TestCase):
    def test_vm_not_board(self):
        r=value(json.dumps(A).encode(),"a"*64,SOURCE,TREE)
        self.assertFalse(r["openwrtQualified"])
        self.assertFalse(r["physicalHardware"])
    def test_arch_scope(self):
        for d in ({"architecture":"x86_64"},{"hardware_availability":"verified"},{"contracts":{}}):
            with self.assertRaises(ValueError):value(json.dumps(A|d).encode(),"a"*64,SOURCE,TREE)
    def test_bound_identity(self):
        with self.assertRaises(ValueError):value(b" "*262145,"a"*64,SOURCE,TREE)
        with self.assertRaises(ValueError):value(json.dumps(A).encode(),"a"*64,SOURCE,"e"*40)
