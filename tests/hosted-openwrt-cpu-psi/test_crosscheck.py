import unittest
from copy import deepcopy
from crosscheck import crosscheck
def data():
    mask={"online":"0-1","offline":"","present":"0-1","possible":"0-1"}
    def raw(n):return f"some avg10=0.00 avg60=0.00 avg300=0.00 total={n}|full avg10=0.00 avg60=0.00 avg300=0.00 total=0|"
    before={"masks":mask,"pressure":{"cpu":raw(4),"memory":raw(4),"io":None}}
    after={"masks":mask,"pressure":{"cpu":raw(9),"memory":raw(9),"io":None}}
    cpu={"online":{"status":"observed","cpus":[0,1]},"offline":{"status":"observed","cpus":[]},"present":{"status":"observed","cpus":[0,1]},"possible":{"status":"observed","cpus":[0,1]},"process_affinity":"not_assessed","state_change":"none"}
    def sample(n):
        val=lambda x:{"status":"observed","total_stall_us":str(x)}
        return {"cpu":{"status":"observed","some":val(n),"full":{"status":"not_applicable"}},"memory":{"status":"observed","some":val(n),"full":val(0)},"io":{"status":"unavailable"}}
    series={"sample_count":2,"requested_gap_ms":100,"workload_execution":"none","samples":[{"pressure":sample(6)},{"pressure":sample(8)}]}
    return before,after,cpu,sample(5),series
class Evidence(unittest.TestCase):
    def test_positive(self):self.assertEqual(crosscheck(*data())["status"],"pass")
    def test_some_outside_raw(self):
        d=data();d[3]["memory"]["some"]["total_stall_us"]="10"
        with self.assertRaises(AssertionError):crosscheck(*d)
    def test_cpu_full_not_observed_zero(self):
        d=data();d[3]["cpu"]["full"]={"status":"observed","total_stall_us":"0"}
        with self.assertRaises(AssertionError):crosscheck(*d)
    def test_empty_mask_not_missing(self):
        d=data();d[2]["offline"]={"status":"unavailable"}
        with self.assertRaises(AssertionError):crosscheck(*d)
    def test_missing_not_zero(self):
        d=data();d[3]["io"]={"status":"observed","some":{"total_stall_us":"0"}}
        with self.assertRaises(AssertionError):crosscheck(*d)
unittest.main()
