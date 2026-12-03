from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from plan_board_bringup import preview  # noqa: E402


class BoardBringupTest(unittest.TestCase):
    def setUp(self):
        self.run_id = "0123456789abcdef0123456789abcdef"
        self.cap = {"capabilities_schema_version": 1, "os_target": "linux",
                    "contracts": {"passive_qualification": {
                        "observation_schema": 1, "evidence_schema": 1,
                        "run_id": "hex32", "max_evidence_bytes": 1048576}}}

    def check(self, pcie=None, edac=None):
        return preview(self.cap, self.run_id, "/tmp/new-run/result.json", pcie, edac)

    def test_ipmi_class_preview_is_opt_in_and_requires_exact_passive_contract(self):
        key = "passive_ipmi_class_inventory"
        step_id = "selected_ipmi_class_inventory"
        row = {"schema": 1, "scope": "sysfs_class_registrations_only", "bmc_commands": False}

        def selected(flag):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json", ipmi_inventory=flag)
            self.assertEqual(result["execution"], "none")
            self.assertEqual(result["hardware_availability"], "not_checked")
            self.assertNotIn("ipmi", result["passive_plan"]["argv"])
            return [step for step in result["steps"] if step["id"] == step_id]

        fallback = [{"id": step_id, "status": "unsupported"}]
        self.assertEqual(selected(True), fallback)
        for change in ({"schema": True}, {"bmc_commands": 0}, {"bmc_commands": True},
                       {"scope": "bmc_health"}, {"extra": False}):
            self.cap["contracts"][key] = {**row, **change}
            self.assertEqual(selected(True), fallback)
        self.cap["contracts"][key] = row
        self.assertEqual(selected(False), [])
        self.assertEqual(selected(True), [{
            "id": step_id, "status": "planned",
            "argv": ["eld-engine", "inventory", "ipmi"], "scope": "standalone_readonly",
            "max_stdout_bytes": 4096, "bmc_health": "not_assessed", "state_change": "none",
        }])
        with self.assertRaisesRegex(ValueError, "IPMI inventory"):
            selected(1)

    def test_ipmi_cli_rejects_unselected_or_changed_capability_bytes(self):
        self.cap["contracts"]["passive_ipmi_class_inventory"] = {
            "schema": 1, "scope": "sysfs_class_registrations_only", "bmc_commands": False,
        }
        payload = json.dumps(self.cap).encode()
        digest = sha256(payload).hexdigest()
        with TemporaryDirectory() as temp:
            root = Path(temp)
            saved, output = root / "capabilities.json", root / "uncreated" / "run.json"
            saved.write_bytes(payload)
            cli = [sys.executable, "-B", str(Path(__file__).resolve().parents[1]
                                           / "scripts" / "plan_board_bringup.py"),
                   "--capabilities", str(saved), "--run-id", self.run_id,
                   "--evidence-path", str(output), "--ipmi-inventory"]

            def run(*args):
                return subprocess.run(cli + list(args), capture_output=True, timeout=5)

            for args, error in (((), b"selected capabilities SHA-256"),
                                (("--capabilities-sha256", "0" * 64), b"differ from expected")):
                with self.subTest(args=args):
                    result = run(*args)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(result.stdout)
                    self.assertIn(error, result.stderr)
                    self.assertFalse(output.parent.exists())
            result = run("--capabilities-sha256", digest)
            self.assertEqual(result.returncode, 0, result.stderr)
            row = json.loads(result.stdout)
            self.assertEqual(row["execution"], "none")
            self.assertEqual(next(x["argv"] for x in row["steps"]
                                  if x["id"] == "selected_ipmi_class_inventory"),
                             ["eld-engine", "inventory", "ipmi"])
            self.assertFalse(output.parent.exists())
            saved.write_bytes(payload + b" ")
            result = run("--capabilities-sha256", digest)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            self.assertIn(b"differ from expected", result.stderr)

    def test_power_supply_preview_requires_selected_name_and_exact_contract(self):
        key, step = "passive_power_supply_state", "selected_power_supply_state"
        row = {"schema": 1, "scope": "selected_sysfs_status_only", "state_change": "none"}

        def selected(name):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json", power_supply=name)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("power-supply", plan["passive_plan"]["argv"])
            return [x for x in plan["steps"] if x["id"] == step]

        for bad in ("../AC", "", "/AC", True, "AC;true", "A" * 65):
            with self.assertRaisesRegex(ValueError, "selected power supply"):
                selected(bad)
        fallback = [{"id": step, "status": "unsupported"}]
        self.assertEqual(selected("AC"), fallback)
        for change in ({"schema": True}, {"scope": "health"}, {"state_change": "write"}, {"other": 1}):
            self.cap["contracts"][key] = {**row, **change}
            self.assertEqual(selected("AC"), fallback)
        self.cap["contracts"][key] = row
        self.assertEqual(selected(None), [])
        self.assertEqual(selected("AC:0"), [{
            "id": step, "status": "planned",
            "argv": ["eld-engine", "inventory", "power-supply", "--supply", "AC:0"],
            "scope": "standalone_readonly", "max_stdout_bytes": 4096,
            "hardware_health": "not_assessed", "state_change": "none",
        }])

    def test_power_supply_cli_refuses_unpinned_and_changed_capabilities_without_writes(self):
        self.cap["contracts"]["passive_power_supply_state"] = {
            "schema": 1, "scope": "selected_sysfs_status_only", "state_change": "none",
        }
        payload = json.dumps(self.cap).encode()
        digest = sha256(payload).hexdigest()
        with TemporaryDirectory() as temp:
            root = Path(temp)
            saved, output = root / "capabilities.json", root / "uncreated" / "run.json"
            saved.write_bytes(payload)
            cli = [sys.executable, "-B", str(Path(__file__).resolve().parents[1]
                                           / "scripts" / "plan_board_bringup.py"),
                   "--capabilities", str(saved), "--run-id", self.run_id,
                   "--evidence-path", str(output), "--power-supply=AC:0"]

            def run(*args):
                process = subprocess.run(cli + list(args), capture_output=True, timeout=5)
                self.assertFalse(output.parent.exists())
                return process

            for args, error in (((), b"selected capabilities SHA-256"),
                                (("--capabilities-sha256", "0" * 64), b"differ from expected")):
                with self.subTest(args=args):
                    result = run(*args)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(result.stdout)
                    self.assertIn(error, result.stderr)
                    self.assertEqual(saved.read_bytes(), payload)
            result = run("--capabilities-sha256", digest)
            self.assertEqual(result.returncode, 0, result.stderr)
            preview = json.loads(result.stdout)
            self.assertEqual(preview["execution"], "none")
            self.assertEqual(preview["hardware_availability"], "not_checked")
            self.assertEqual(next(row["argv"] for row in preview["steps"]
                                  if row["id"] == "selected_power_supply_state"),
                             ["eld-engine", "inventory", "power-supply", "--supply", "AC:0"])
            self.assertEqual(saved.read_bytes(), payload)
            saved.write_bytes(payload + b" ")
            result = run("--capabilities-sha256", digest)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            self.assertIn(b"differ from expected", result.stderr)
            self.assertEqual(saved.read_bytes(), payload + b" ")

    def test_network_driver_preview_requires_explicit_interface_and_supported_abi(self):
        key, step_id = "passive_network_driver_info", "selected_network_driver_info"

        def selected(interface=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             network_driver_interface=interface)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("driver-info", result["passive_plan"]["argv"])
            return [step for step in result["steps"] if step["id"] == step_id]

        for interface in (True, "../eth0", ".", "..", "eth0;cmd", "", "1234567890123456"):
            with self.subTest(interface=interface), self.assertRaisesRegex(ValueError, "NIC driver"):
                selected(interface)
        fallback = [{"id": step_id, "status": "unsupported"}]
        self.assertEqual(selected("eth0"), fallback)
        row = {"schema": 1, "scope": "driver_reported_labels_only", "abi_supported": True}
        for change in ({"abi_supported": False}, {"abi_supported": 1}, {"schema": True},
                       {"scope": "firmware_verified"}, {"extra": 1}):
            self.cap["contracts"][key] = {**row, **change}
            self.assertEqual(selected("eth0"), fallback)
        self.cap["contracts"][key] = row
        self.assertEqual(selected(), [])
        self.assertEqual(selected("eth0.1"), [{
            "id": step_id, "status": "planned",
            "argv": ["eld-engine", "network", "driver-info", "--interface", "eth0.1"],
            "scope": "standalone_readonly", "max_stdout_bytes": 4096,
            "hardware_health": "not_assessed", "state_change": "none",
        }])

    def test_thermal_trip_preview_requires_pair_and_exact_read_only_contract(self):
        key, step_id = "passive_thermal_trip", "selected_thermal_trip"

        def selected(zone=None, trip=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             thermal_trip_zone=zone, thermal_trip_index=trip)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("trip", result["passive_plan"]["argv"])
            return [step for step in result["steps"] if step["id"] == step_id]

        for zone, trip in ((None, 0), ("thermal_zone0", None), ("thermal_zone00", 0),
                           ("../thermal_zone0", 0), (True, 0), ("thermal_zone0", -1),
                           ("thermal_zone0", 4096), ("thermal_zone0", False), ("thermal_zone0", "0")):
            with self.subTest(zone=zone, trip=trip), self.assertRaisesRegex(ValueError, "thermal zone and bounded trip"):
                selected(zone, trip)
        fallback = [{"id": step_id, "status": "unsupported"}]
        self.assertEqual(selected("thermal_zone0", 0), fallback)
        row = {"schema": 1, "scope": "kernel_trip_attributes_only", "sample_relation": "separate_reads"}
        for change in ({"schema": True}, {"scope": "thermal_policy"}, {"sample_relation": "atomic"}, {"extra": 1}):
            self.cap["contracts"][key] = {**row, **change}
            self.assertEqual(selected("thermal_zone0", 0), fallback)
        self.cap["contracts"][key] = row
        self.assertEqual(selected(), [])
        self.assertEqual(selected("thermal_zone0", 0), [{
            "id": step_id, "status": "planned",
            "argv": ["eld-engine", "thermal", "trip", "--zone", "thermal_zone0", "--trip", "0"],
            "scope": "standalone_readonly", "max_stdout_bytes": 4096, "state_change": "none",
        }])

    def test_cpu_cache_preview_is_explicit_read_only_and_contract_bound(self):
        key, step_id = "passive_cpu_cache", "selected_cpu_cache"

        def selected(cpu=None, index=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             cpu_cache_cpu=cpu, cpu_cache_index=index)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("cache", result["passive_plan"]["argv"])
            return [step for step in result["steps"] if step["id"] == step_id]

        for cpu, index in ((None, 0), (0, None), (-1, 0), (10000000, 0), (False, 0),
                           ("0", 0), (0, -1), (0, 4096), (0, False), (0, "0")):
            with self.subTest(cpu=cpu, index=index), self.assertRaisesRegex(ValueError, "CPU and cache index"):
                selected(cpu, index)
        fallback = [{"id": step_id, "status": "unsupported"}]
        self.assertEqual(selected(0, 0), fallback)
        row = {"schema": 1, "scope": "kernel_cache_labels_only", "sample_relation": "separate_reads"}
        for change in ({"schema": True}, {"scope": "physical_cache"}, {"sample_relation": "atomic"}, {"extra": 1}):
            self.cap["contracts"][key] = {**row, **change}
            self.assertEqual(selected(0, 0), fallback)
        self.cap["contracts"][key] = row
        self.assertEqual(selected(), [])
        self.assertEqual(selected(0, 0), [{
            "id": step_id, "status": "planned",
            "argv": ["eld-engine", "cpu", "cache", "--cpu", "0", "--index", "0"],
            "scope": "standalone_readonly", "max_stdout_bytes": 131072,
            "performance": "not_assessed", "state_change": "none",
        }])

    def test_cpu_topology_preview_requires_explicit_selection_and_exact_contract(self):
        key, step_id = "passive_cpu_topology", "selected_cpu_topology"
        def selected(cpu=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json", cpu_topology_cpu=cpu)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("topology", result["passive_plan"]["argv"])
            return [step for step in result["steps"] if step["id"] == step_id]

        for cpu in (-1, 10000000, False, "0"):
            with self.subTest(cpu=cpu), self.assertRaisesRegex(ValueError, "CPU topology index"):
                selected(cpu)
        fallback = [{"id": step_id, "status": "unsupported"}]
        self.assertEqual(selected(0), fallback)
        row = {"schema": 1, "scope": "kernel_labels_only", "sample_relation": "separate_reads"}
        for change in ({"schema": True}, {"scope": "physical_verified"}, {"sample_relation": "atomic"}, {"extra": 1}):
            self.cap["contracts"][key] = {**row, **change}
            self.assertEqual(selected(0), fallback)
        self.cap["contracts"][key] = row
        self.assertEqual(selected(), [])
        self.assertEqual(selected(0), [{
            "id": step_id, "status": "planned",
            "argv": ["eld-engine", "cpu", "topology", "--cpu", "0"],
            "scope": "standalone_readonly", "max_stdout_bytes": 131072,
            "physical_topology": "not_verified", "state_change": "none",
        }])

    def test_cpu_availability_preview_requires_exact_opt_in_contract(self):
        key, step_id = "passive_cpu_availability", "selected_cpu_availability"
        def selected(flag=False):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json", cpu_availability=flag)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("availability", plan["passive_plan"]["argv"])
            return [step for step in plan["steps"] if step["id"] == step_id]

        fallback = [{"id": step_id, "status": "unsupported"}]
        self.assertEqual(selected(True), fallback)
        row = {"schema": 1, "scope": "kernel_cpu_masks_only", "sample_relation": "separate_reads"}
        for change in ({"schema": True}, {"scope": "process_affinity"}, {"sample_relation": "atomic"}, {"extra": 1}):
            self.cap["contracts"][key] = {**row, **change}
            self.assertEqual(selected(True), fallback)
        self.cap["contracts"][key] = row
        self.assertEqual(selected(), [])
        self.assertEqual(selected(True), [{
            "id": step_id, "status": "planned", "argv": ["eld-engine", "cpu", "availability"],
            "scope": "standalone_readonly", "max_stdout_bytes": 524288,
            "process_affinity": "not_assessed", "state_change": "none",
        }])
        with self.assertRaisesRegex(ValueError, "CPU availability"):
            selected(1)

    def test_edac_scrub_preview_is_explicit_and_never_claims_coverage(self):
        key = "passive_edac_scrub_rate"
        step_id = "selected_edac_scrub_rate"
        def selected(controller=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           edac_scrub_rate_controller=controller)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("edac-scrub-rate", plan["passive_plan"]["argv"])
            return [step for step in plan["steps"] if step["id"] == step_id]

        self.assertEqual(selected(), [])
        for controller in ("", "../mc0", "--help", "mc00", True):
            with self.subTest(controller=controller), self.assertRaisesRegex(ValueError, "EDAC scrub-rate"):
                selected(controller)
        row = {"schema": 1, "scope": "legacy_controller_attribute_only"}
        fallback = [{"id": step_id, "status": "unsupported"}]
        self.assertEqual(selected("mc0"), fallback)
        for change in ({"schema": True}, {"schema": 2}, {"scope": "scrub_start"}, {"extra": "x"}):
            self.cap["contracts"][key] = {**row, **change}
            self.assertEqual(selected("mc0"), fallback)
        self.cap["contracts"][key] = row
        self.assertEqual(selected("mc0"), [{
            "id": step_id, "status": "planned",
            "argv": ["eld-engine", "ram", "edac-scrub-rate", "--controller", "mc0"],
            "scope": "standalone_readonly", "max_stdout_bytes": 2048,
            "coverage": "not_assessed", "state_change": "none",
        }])

    def test_board_firmware_preview_does_not_claim_board_support(self):
        def selected(explicit=False):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             board_firmware=explicit)
            self.assertEqual(result["execution"], "none")
            return [x for x in result["steps"] if x["id"] == "selected_board_firmware"]

        self.assertEqual(selected(), [])
        missing = [{"id": "selected_board_firmware", "status": "unsupported"}]
        self.assertEqual(selected(True), missing)
        key = "passive_board_firmware"
        row = {"schema": 1, "scope": "dmi_bios_metadata", "sample_relation": "separate_reads"}
        self.cap["contracts"][key] = row.copy()
        self.assertEqual(selected(True), [{
            "id": "selected_board_firmware", "status": "planned",
            "argv": ["eld-engine", "board", "firmware"], "scope": "standalone_readonly",
            "max_stdout_bytes": 8192, "device_tree_firmware": "not_assessed",
            "device_support": "not_verified", "firmware_authenticity": "not_verified",
        }])
        for change in ({"schema": True}, {"scope": "device_tree"}, {"sample_relation": "atomic"}, {"extra": 1}):
            self.cap["contracts"][key] = {**row, **change}
            self.assertEqual(selected(True), missing)
        with self.assertRaises(ValueError):
            selected(1)

    def test_memory_capacity_preview_is_opt_in_and_requires_exact_contract(self):
        def selected(requested=False):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json", memory_capacity=requested)
            self.assertEqual(result["execution"], "none")
            return [step for step in result["steps"] if step["id"] == "selected_memory_capacity"]

        self.assertEqual(selected(), [])
        fallback = [{"id": "selected_memory_capacity", "status": "unsupported"}]
        self.assertEqual(selected(True), fallback)
        key = "passive_memory_capacity"
        self.cap["contracts"][key] = {"schema": 1, "scope": "procfs_meminfo"}
        self.assertEqual(selected(True), [{
            "id": "selected_memory_capacity", "status": "planned",
            "argv": ["eld-engine", "memory", "capacity"], "max_stdout_bytes": 8192,
            "scope": "standalone_readonly", "pressure": "not_assessed",
        }])
        self.cap["contracts"][key]["schema"] = True
        self.assertEqual(selected(True), fallback)
        self.cap["contracts"][key] = {"schema": 1, "scope": "other"}
        self.assertEqual(selected(True), fallback)
        with self.assertRaises(ValueError):
            selected("true")

    def test_cpufreq_stats_asks_for_exact_contract_without_executing(self):
        def selected(policy=None, ordinary=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             cpufreq_stats_policy=policy, cpufreq_policy=ordinary)
            self.assertEqual(result["execution"], "none")
            return [step for step in result["steps"] if step["id"] == "selected_cpufreq_stats"]

        self.assertEqual(selected(ordinary="policy0"), [])
        self.assertEqual(selected("policy0"), [{"id": "selected_cpufreq_stats", "status": "unsupported"}])
        for bad in ("../policy0", "policy00", "policy10000000", "policy0;id", True):
            with self.assertRaises(ValueError):
                selected(bad)
        contract = {"schema": 1, "scope": "explicit_policy_only", "sample_relation": "separate_reads"}
        self.cap["contracts"]["passive_cpufreq_stats"] = contract
        self.assertEqual(selected("policy0"), [{
            "id": "selected_cpufreq_stats", "status": "planned",
            "argv": ["eld-engine", "cpufreq", "stats", "--policy", "policy0"],
            "max_stdout_bytes": 16384, "scope": "standalone_readonly",
            "continuity": "not_assessed", "throttling": "not_assessed",
        }])
        contract["schema"] = True
        self.assertEqual(selected("policy0")[0]["status"], "unsupported")

    def test_iommu_preview_is_explicit_and_nonexecuting(self):
        def selected(device=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           pcie_iommu_device=device)
            self.assertEqual(plan["execution"], "none")
            return [x for x in plan["steps"] if x["id"] == "selected_pcie_iommu"]

        self.assertEqual(selected(), [])
        skipped = [{"id": "selected_pcie_iommu", "status": "unsupported"}]
        self.assertEqual(selected("0000:01:00.0"), skipped)
        for bad in ("../sys", "0000:01:00.8", "0000:01:20.0", "0000:01:00.0; id"):
            with self.assertRaises(ValueError):
                selected(bad)
        row = {"schema": 1, "scope": "one_kernel_group", "max_members": 1024}
        self.cap["contracts"]["passive_pcie_iommu"] = row
        self.assertEqual(selected("0000:01:00.0"), [{
            "id": "selected_pcie_iommu", "status": "planned",
            "argv": ["eld-engine", "pcie", "iommu", "--device", "0000:01:00.0"],
            "scope": "standalone_readonly", "device": "0000:01:00.0",
            "max_stdout_bytes": 32768, "dma_isolation": "not_assessed",
        }])
        row["schema"] = True
        self.assertEqual(selected("0000:01:00.0"), skipped)

    def test_queue_steering_needs_both_explicit_selectors_and_known_contract(self):
        def selected(interface=None, queue=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           steering_interface=interface, steering_queue=queue)
            self.assertEqual(plan["execution"], "none")
            return [x for x in plan["steps"] if x["id"] == "selected_network_queue_steering"]

        self.assertEqual(selected(), [])
        skipped = [{"id": "selected_network_queue_steering", "status": "unsupported"}]
        self.assertEqual(selected("lo", "tx-0"), skipped)
        for interface, queue in (("lo", None), (None, "rx-1"), ("..", "tx-0"),
                                 ("lo", "tx-01"), ("lo", "rx-4294967296")):
            with self.assertRaisesRegex(ValueError, "explicit RX or TX queue"):
                selected(interface, queue)
        contract = {"schema": 1, "scope": "explicit_queue_only", "max_mask_bits": 4096}
        self.cap["contracts"]["passive_network_queue_steering"] = contract
        self.assertEqual(selected("lo", "tx-0"), [{
            "id": "selected_network_queue_steering", "status": "planned", "scope": "standalone_readonly",
            "interface": "lo", "queue": "tx-0", "max_stdout_bytes": 64*1024,
            "traffic_steering": "not_assessed",
            "argv": ["eld-engine", "network", "queue-steering", "--interface", "lo", "--queue", "tx-0"],
        }])
        contract["max_mask_bits"] = 4097
        self.assertEqual(selected("lo", "tx-0"), skipped)

    def test_irq_counts_preview_is_explicit_and_does_not_infer_rate_or_device(self):
        def selected(irq=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json", irq_counts_number=irq)
            self.assertEqual(plan["execution"], "none")
            return [x for x in plan["steps"] if x["id"] == "selected_irq_counts"]

        self.assertEqual(selected(), [])
        skipped = [{"id": "selected_irq_counts", "status": "unsupported"}]
        self.assertEqual(selected(0), skipped)
        for invalid in (True, -1, 1 << 31, "0"):
            with self.assertRaisesRegex(ValueError, "IRQ count selector"):
                selected(invalid)
        contract = {"schema": 1, "scope": "explicit_irq_only",
                    "sample_relation": "single_proc_read", "max_cpu_columns": 4096}
        self.cap["contracts"]["passive_irq_counts"] = contract
        self.assertEqual(selected(0), [{
            "id": "selected_irq_counts", "status": "planned", "scope": "standalone_readonly",
            "irq": 0, "max_stdout_bytes": 256*1024, "rate": "not_calculated",
            "device_attribution": "not_assessed", "argv": ["eld-engine", "irq", "counts", "--irq", "0"],
        }])
        contract["sample_relation"] = "atomic"
        self.assertEqual(selected(0), skipped)

    def test_pcie_irqs_preview_requires_an_explicit_function_and_known_contract(self):
        def selected(device=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           pcie_irqs_device=device)
            self.assertEqual(plan["execution"], "none")
            self.assertEqual(plan["hardware_availability"], "not_checked")
            return [step for step in plan["steps"] if step["id"] == "selected_pcie_irqs"]

        self.assertEqual(selected(), [])
        expected_skip = [{"id": "selected_pcie_irqs", "status": "unsupported"}]
        device = "0000:00:14.0"
        self.assertEqual(selected(device), expected_skip)
        for invalid in (True, "00:14.0", "0000:00:14.8", "../0000:00:14.0"):
            with self.assertRaisesRegex(ValueError, "invalid requested PCI IRQ function"):
                selected(invalid)
        contract = {"schema": 1, "scope": "explicit_pci_function_only", "max_vectors": 1024}
        self.cap["contracts"]["passive_pcie_irqs"] = contract
        self.assertEqual(selected(device), [{
            "id": "selected_pcie_irqs", "status": "planned", "scope": "standalone_readonly",
            "device": device, "max_stdout_bytes": 48*1024, "routing_health": "not_assessed",
            "argv": ["eld-engine", "pcie", "irqs", "--device", device],
        }])
        contract["max_vectors"] = 1025
        self.assertEqual(selected(device), expected_skip)

    def test_irq_affinity_preview_is_bounded_and_explicit(self):
        def selected(irq=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           irq_affinity_number=irq)
            self.assertEqual(plan["execution"], "none")
            return [step for step in plan["steps"] if step["id"] == "selected_irq_affinity"]

        self.assertEqual(selected(), [])
        self.assertEqual(selected(0), [{"id": "selected_irq_affinity", "status": "unsupported"}])
        for irq in (True, -1, 2**31, "0"):
            with self.assertRaisesRegex(ValueError, "invalid requested IRQ"):
                selected(irq)
        self.cap["contracts"]["passive_irq_affinity"] = {
            "schema": 1, "scope": "explicit_irq_only", "sample_relation": "atomic"}
        self.assertEqual(selected(0)[0]["status"], "unsupported")
        self.cap["contracts"]["passive_irq_affinity"]["sample_relation"] = "separate_reads"
        step, = selected(0)
        self.assertEqual(step["argv"], ["eld-engine", "irq", "affinity", "--irq", "0"])
        self.assertEqual(step["routing_health"], "not_assessed")
        self.assertEqual(step["max_stdout_bytes"], 240*1024)

    def test_edac_window_preview_is_not_a_passive_snapshot_or_an_execution(self):
        def selected(controller=None, ms=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             edac_window_controller=controller, edac_window_ms=ms)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("--edac-controller", result["passive_plan"]["argv"])
            return [step for step in result["steps"] if step["id"] == "selected_edac_window"]

        self.assertEqual(selected(), [])
        self.assertEqual(selected("mc0", 25), [{"id": "selected_edac_window", "status": "unsupported"}])
        for pair in (("mc0", None), (None, 25), ("../mc0", 25), ("mc0", True), ("mc0", 2001)):
            with self.assertRaisesRegex(ValueError, "bounded window"):
                selected(*pair)
        self.cap["contracts"]["passive_edac_window"] = {
            "schema": 1, "scope": "selected_snapshot", "max_sample_wait_ms": 2000}
        self.assertEqual(selected("mc0", 25)[0]["status"], "unsupported")
        self.cap["contracts"]["passive_edac_window"]["scope"] = "selected_controller"
        step, = selected("mc0", 25)
        self.assertEqual(step["argv"], ["eld-engine", "ram", "edac", "--controller", "mc0", "--sample-ms", "25"])
        self.assertEqual((step["scope"], step["workload_execution"], step["max_stdout_bytes"]),
                         ("standalone_readonly", "none", 4096))

    def test_vmstat_window_preview_requires_explicit_wait_and_supported_contract(self):
        def selected(ms=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json", vmstat_window_ms=ms)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("vmstat-window", result["passive_plan"]["argv"])
            return [step for step in result["steps"] if step["id"] == "selected_vmstat_window"]

        self.assertEqual(selected(), [])
        self.assertEqual(selected(25)[0]["status"], "unsupported")
        for row in ({"schema": True, "max_sample_wait_ms": 2000},
                    {"schema": 1, "max_sample_wait_ms": 24},
                    {"schema": 1, "max_sample_wait_ms": 2001}):
            self.cap["contracts"]["passive_vmstat_window"] = row
            self.assertEqual(selected(25)[0]["status"], "unsupported")
        self.cap["contracts"]["passive_vmstat_window"] = {"schema": 1, "max_sample_wait_ms": 2000}
        step, = selected(25)
        self.assertEqual(step["argv"], ["eld-engine", "memory", "vmstat-window", "--sample-ms", "25"])
        self.assertEqual((step["max_stdout_bytes"], step["workload_execution"], step["rate"]),
                         (4096, "none", "not_assessed"))
        for bad in (False, 0, 2001, "25"):
            with self.assertRaises(ValueError):
                selected(bad)

    def test_block_queue_preview_is_explicit_and_requires_exact_scope(self):
        key = "passive_block_queue_profile"

        def selected(device=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json", block_queue_device=device)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("block-queue", result["passive_plan"]["argv"])
            return [step for step in result["steps"] if step["id"] == "selected_block_queue_profile"]

        self.assertEqual(selected(), [])
        self.assertEqual(selected("sda"), [{"id": "selected_block_queue_profile", "status": "unsupported"}])
        self.cap["contracts"][key] = {"schema": True, "scope": "selected_queue_attributes_only"}
        self.assertEqual(selected("sda")[0]["status"], "unsupported")
        self.cap["contracts"][key] = {"schema": 1, "scope": "selected_block_device_only"}
        self.assertEqual(selected("sda")[0]["status"], "unsupported")
        self.cap["contracts"][key]["scope"] = "selected_queue_attributes_only"
        result, = selected("sda")
        self.assertEqual(result["argv"], ["eld-engine", "storage", "block-queue", "--device", "sda"])
        self.assertEqual(result["scope"], "standalone_readonly")
        self.assertEqual(result["max_stdout_bytes"], 4096)
        self.assertEqual(result["media_type"], "not_assessed")
        self.assertEqual(result["throughput"], "not_assessed")
        with self.assertRaises(ValueError):
            selected("../sda")

    def test_hdmi_preview_explicit_selected_only(self):
        name = "card1-HDMI-A-1"
        key = "passive_hdmi_connector"

        def selected(selector=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json", hdmi_connector=selector)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("hdmi", plan["passive_plan"]["argv"])
            return [step for step in plan["steps"] if step["id"] == "selected_hdmi_connector"]

        self.assertEqual(selected(), [])
        self.assertEqual(selected(name)[0]["status"], "unsupported")
        self.cap["contracts"][key] = {"schema": True, "scope": "selected_drm_attributes_only"}
        self.assertEqual(selected(name)[0]["status"], "unsupported")
        self.cap["contracts"][key]["schema"] = 1
        step, = selected(name)
        self.assertEqual(step["argv"], ["eld-engine", "hdmi", "connector", "--connector", name])
        self.assertEqual((step["max_stdout_bytes"], step["active_timing"]), (8192, "not_assessed"))
        with self.assertRaisesRegex(ValueError, "invalid requested HDMI"):
            selected("../card1-HDMI-A-1")

    def test_reset_method_control_is_only_a_read_only_preview(self):
        addr = "0000:01:00.0"
        key = "passive_pcie_reset_methods"
        cap = {"schema": 1, "scope": "explicit_pci_function_only"}

        def steps(selected=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           pcie_reset_methods_device=selected)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("reset-methods", plan["passive_plan"]["argv"])
            return [step for step in plan["steps"] if step["id"] == "selected_pcie_reset_methods"]

        self.assertEqual(steps(), [])
        with self.assertRaises(ValueError):
            steps("--help")
        for invalid in (None, {**cap, "schema": True}, {**cap, "writes": True}):
            self.cap["contracts"][key] = invalid
            self.assertEqual(steps(addr), [{"id": "selected_pcie_reset_methods", "status": "unsupported"}])
        self.cap["contracts"][key] = cap
        selected, = steps(addr)
        self.assertEqual(selected["argv"], ["eld-engine", "pcie", "reset-methods", "--device", addr])
        self.assertEqual(selected["state_change"], "none")
        self.assertEqual(selected["reset_effectiveness"], "not_assessed")

    def test_reset_method_preview_cli_validates_exact_input(self):
        self.cap["contracts"]["passive_pcie_reset_methods"] = {
            "schema": 1, "scope": "explicit_pci_function_only",
        }
        with TemporaryDirectory() as temp:
            file = Path(temp) / "capabilities.json"
            payload = json.dumps(self.cap).encode()
            file.write_bytes(payload)
            script = Path(__file__).resolve().parents[1] / "scripts/plan_board_bringup.py"
            command = [sys.executable, "-EB", str(script), "--capabilities", str(file),
                       "--run-id", self.run_id, "--evidence-path", temp + "/result.json",
                       "--pcie-reset-methods-device", "0000:01:00.0", "--capabilities-sha256"]
            ok = subprocess.run(command + [sha256(payload).hexdigest()], capture_output=True, check=True)
            result = json.loads(ok.stdout)
            self.assertEqual(result["execution"], "none")
            self.assertIn("selected_pcie_reset_methods", {step["id"] for step in result["steps"]})
            self.assertEqual(list(Path(temp).iterdir()), [file])
            rejected = subprocess.run(command + ["0" * 64], capture_output=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertFalse(rejected.stdout)

    def test_runtime_pm_window_needs_both_selectors_and_exact_capability(self):
        key = "passive_pcie_runtime_pm_window"
        device = "0000:01:00.0"
        cap = {"schema": 1, "scope": "explicit_pci_function_only", "max_wait_ms": 2000}

        def planned(address=None, delay=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           pcie_runtime_pm_window_device=address, pcie_runtime_pm_window_ms=delay)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("runtime-pm-window", plan["passive_plan"]["argv"])
            return [step for step in plan["steps"] if step["id"] == "selected_pcie_runtime_pm_window"]

        self.assertEqual(planned(), [])
        for address, delay in ((None, 250), (device, None), ("--help", 250), (device, 0),
                               (device, True), (device, 2001), (device, "250")):
            with self.subTest(address=address, delay=delay), self.assertRaises(ValueError):
                planned(address, delay)
        for contract in (None, {**cap, "schema": True}, {**cap, "max_wait_ms": 2000.0},
                         {**cap, "max_wait_ms": 1000}, {**cap, "scope": "all_functions"},
                         {**cap, "writes": True}):
            with self.subTest(contract=contract):
                self.cap["contracts"][key] = contract
                self.assertEqual(planned(device, 250), [
                    {"id": "selected_pcie_runtime_pm_window", "status": "unsupported"}])
        self.cap["contracts"][key] = cap
        for wait in (1, 250, 2000):
            step, = planned(device, wait)
            self.assertEqual(step["argv"], ["eld-engine", "pcie", "runtime-pm-window", "--device",
                                            device, "--sample-ms", str(wait)])
            self.assertEqual(step["scope"], "standalone_readonly")
            self.assertEqual(step["requested_wait_ms"], wait)
            self.assertEqual(step["state_change"], "none")
            self.assertEqual(step["energy"], "not_assessed")
            self.assertEqual(step["max_stdout_bytes"], 8192)

    def test_pcie_runtime_pm_preview_requires_explicit_bdf_and_exact_contract(self):
        key = "passive_pcie_runtime_pm"
        device = "0000:01:00.0"

        def planned(address=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           pcie_runtime_pm_device=address)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("runtime-pm", plan["passive_plan"]["argv"])
            return [step for step in plan["steps"] if step["id"] == "selected_pcie_runtime_pm"]

        self.assertEqual(planned(), [])
        for invalid in ("", "--help", "../0000:01:00.0", "0000:01:20.0", "0000:01:00.8", True):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "runtime power BDF"):
                planned(invalid)
        self.assertEqual(planned(device), [{"id": "selected_pcie_runtime_pm", "status": "unsupported"}])
        for contract in (None, {"schema": True, "scope": "explicit_pci_function_only"},
                         {"schema": 2, "scope": "explicit_pci_function_only"},
                         {"schema": 1, "scope": "all_functions"},
                         {"schema": 1, "scope": "explicit_pci_function_only", "writes": True}):
            with self.subTest(contract=contract):
                self.cap["contracts"][key] = contract
                self.assertEqual(planned(device), [{"id": "selected_pcie_runtime_pm", "status": "unsupported"}])
        self.cap["contracts"][key] = {"schema": 1, "scope": "explicit_pci_function_only"}
        step, = planned(device)
        self.assertEqual(step["argv"], ["eld-engine", "pcie", "runtime-pm", "--device", device])
        self.assertEqual(step["scope"], "standalone_readonly")
        self.assertEqual(step["state_change"], "none")
        self.assertEqual(step["energy"], "not_assessed")
        self.assertEqual(step["max_stdout_bytes"], 8192)

    def test_pcie_sriov_preview_is_explicit_and_readonly(self):
        key = "passive_pcie_sriov"
        device = "0000:01:00.0"

        def planned(address=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           pcie_sriov_device=address)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("sriov", plan["passive_plan"]["argv"])
            return [step for step in plan["steps"] if step["id"] == "selected_pcie_sriov"]

        self.assertEqual(planned(), [])
        for malformed in ("-V", "../0000:01:00.0", "0000:01:20.0", True):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                planned(malformed)
        for contract in (None, {"schema": True, "scope": "explicit_pci_function_only"},
                         {"schema": 1, "scope": "all_functions"}):
            self.cap["contracts"][key] = contract
            self.assertEqual(planned(device), [{"id": "selected_pcie_sriov", "status": "unsupported"}])
        self.cap["contracts"][key] = {"schema": 1, "scope": "explicit_pci_function_only"}
        step, = planned(device)
        self.assertEqual(step["argv"], ["eld-engine", "pcie", "sriov", "--device", device])
        self.assertEqual(step["state_change"], "none")
        self.assertEqual(step["isolation"], "not_assessed")
        self.assertEqual(step["max_stdout_bytes"], 8192)

    def test_pcie_locality_preview_is_explicit_and_not_a_measurement(self):
        key = "passive_pcie_locality"
        def selected(device=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json", pcie_locality_device=device)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("locality", plan["passive_plan"]["argv"])
            return [step for step in plan["steps"] if step["id"] == "selected_pcie_locality"]

        self.assertEqual(selected(), [])
        for malformed in ("01:00.0", "../0000:01:00.0", "0000:01:00.8", True):
            with self.assertRaises(ValueError):
                selected(malformed)
        device = "0000:01:00.0"
        self.assertEqual(selected(device)[0]["status"], "unsupported")
        self.cap["contracts"][key] = {"schema": 1, "scope": "all_functions"}
        self.assertEqual(selected(device)[0]["status"], "unsupported")
        self.cap["contracts"][key]["scope"] = "explicit_pci_function_only"
        step, = selected(device)
        self.assertEqual(step["argv"], ["eld-engine", "pcie", "locality", "--device", device])
        self.assertEqual((step["latency"], step["measured_affinity"]), ("not_assessed", "not_assessed"))

    def test_kernel_module_preview_is_explicit_and_not_binary_identity(self):
        key = "passive_kernel_module_labels"
        def selected(module=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json", kernel_module=module)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("module", plan["passive_plan"]["argv"])
            return [step for step in plan["steps"] if step["id"] == "selected_kernel_module_labels"]

        self.assertEqual(selected(), [])
        for bad in ("", "../xhci_pci", "foo/bar", "foo\n", "x"*65, True):
            with self.assertRaises(ValueError):
                selected(bad)
        self.assertEqual(selected("xhci_pci")[0]["status"], "unsupported")
        self.cap["contracts"][key] = {"schema": True, "scope": "explicit_module_only"}
        self.assertEqual(selected("xhci_pci")[0]["status"], "unsupported")
        self.cap["contracts"][key]["schema"] = 1
        step, = selected("xhci_pci")
        self.assertEqual(step["argv"], ["eld-engine", "kernel", "module", "--name", "xhci_pci"])
        self.assertEqual((step["module_binary_identity"], step["device_firmware"]),
                         ("not_verified", "not_assessed"))

    def test_hugetlb_preview_requires_a_selected_power_of_two(self):
        key = "passive_hugetlb_pool"
        def selected(size=None):
            out = preview(self.cap, self.run_id, "/tmp/new-run/result.json", hugetlb_size_kib=size)
            self.assertEqual(out["execution"], "none")
            self.assertNotIn("hugepages", out["passive_plan"]["argv"])
            return [v for v in out["steps"] if v["id"] == "selected_hugetlb_pool"]

        self.assertEqual(selected(), [])
        for bad in (True, "2048", 0, 2047, 1 << 31):
            with self.assertRaises(ValueError):
                selected(bad)
        self.assertEqual(selected(2048)[0]["status"], "unsupported")
        self.cap["contracts"][key] = {"schema": 1, "scope": "all_pools"}
        self.assertEqual(selected(2048)[0]["status"], "unsupported")
        self.cap["contracts"][key]["scope"] = "explicit_page_size_only"
        step, = selected(2048)
        self.assertEqual(step["argv"], ["eld-engine", "memory", "hugepages", "--size-kib", "2048"])
        self.assertEqual((step["counter_unit"], step["allocation"]), ("pages", "not_assessed"))

    def test_temperature_preview_requires_unit_neutral_v2(self):
        key = "passive_hwmon_temperature"
        row = {"schema": 2, "scope": "explicit_sensor_channel_only", "unit": "unknown"}

        def selected(sensor=None, channel=None):
            out = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                          temperature_sensor=sensor, temperature_channel=channel)
            self.assertEqual(out["execution"], "none")
            self.assertNotIn("temperature", out["passive_plan"]["argv"])
            return [x for x in out["steps"] if x["id"] == "selected_hwmon_temperature"]

        self.assertEqual(selected(), [])
        for args in (("hwmon2", None), (None, 1), ("hwmon2", 0), ("hwmon2", True), ("../../hwmon2", 1)):
            with self.assertRaises(ValueError):
                selected(*args)
        for bad in ({**row, "schema": 1}, {**row, "unit": "millicelsius"}):
            self.cap["contracts"][key] = bad
            self.assertEqual(selected("hwmon2", 1)[0]["status"], "unsupported")
        self.cap["contracts"][key] = row
        step, = selected("hwmon2", 1)
        self.assertEqual(step["argv"], ["eld-engine", "hwmon", "temperature", "--sensor", "hwmon2", "--channel", "1"])
        self.assertEqual((step["unit"], step["thermal_health"]), ("unknown", "not_assessed"))

    def test_power_preview_is_independent_and_requires_microwatts(self):
        contracts = self.cap["contracts"]
        key = "passive_hwmon_power"
        row = {"schema": 1, "scope": "explicit_sensor_channel_only", "unit": "microwatt"}

        def selected(**selection):
            r = preview(self.cap, self.run_id, "/tmp/new-run/result.json", **selection)
            self.assertEqual(r["execution"], "none")
            self.assertNotIn("power", r["passive_plan"]["argv"])
            return [x for x in r["steps"] if x["id"] == "selected_hwmon_power"]

        self.assertEqual(selected(), [])
        self.assertEqual(selected(fan_sensor="hwmon0", fan_channel=1), [])
        args = {"power_sensor": "hwmon0", "power_channel": 1}
        self.assertEqual(selected(**args)[0]["status"], "unsupported")
        contracts[key] = {**row, "unit": "watt"}
        self.assertEqual(selected(**args)[0]["status"], "unsupported")
        contracts[key] = row
        step, = selected(**args)
        self.assertEqual(step["argv"], ["eld-engine", "hwmon", "power", "--sensor", "hwmon0", "--channel", "1"])
        self.assertEqual((step["max_stdout_bytes"], step["power_health"]), (4096, "not_assessed"))
        for invalid in (dict(power_sensor="hwmon0"), {**args, "power_channel": 0},
                        {**args, "power_sensor": "../../hwmon0"}, {**args, "power_channel": True}):
            with self.assertRaises(ValueError):
                selected(**invalid)

    def test_fan_preview_requires_explicit_pair_and_rpm_contract(self):
        def selected(sensor=None, channel=None):
            r = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                        fan_sensor=sensor, fan_channel=channel)
            self.assertEqual(r["execution"], "none")
            self.assertNotIn("fan", r["passive_plan"]["argv"])
            return [x for x in r["steps"] if x["id"] == "selected_hwmon_fan"]

        self.assertEqual(selected(), [])
        for args in [("hwmon0", None), (None, 1), ("hwmon0", 0), ("hwmon0", True),
                     ("../hwmon0", 1), ("hwmon0", 33), ("hwmon00", 1)]:
            with self.assertRaises(ValueError, msg=str(args)):
                selected(*args)
        self.assertEqual(selected("hwmon0", 1)[0]["status"], "unsupported")
        row = {"schema": 1, "scope": "explicit_sensor_channel_only", "unit": "rpm"}
        self.cap["contracts"]["passive_hwmon_fan"] = row
        step, = selected("hwmon0", 32)
        self.assertEqual(step["argv"], ["eld-engine", "hwmon", "fan", "--sensor", "hwmon0", "--channel", "32"])
        self.assertEqual((step["max_stdout_bytes"], step["cooling_health"]), (4096, "not_assessed"))
        for key, value in [("schema", True), ("unit", "hertz"), ("scope", "all")]:
            self.cap["contracts"]["passive_hwmon_fan"] = {**row, key: value}
            self.assertEqual(selected("hwmon0", 1)[0]["status"], "unsupported")

    def test_voltage_preview_requires_both_selectors_and_exact_unit(self):
        key = "passive_hwmon_voltage"
        def selected(sensor=None, channel=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           voltage_sensor=sensor, voltage_channel=channel)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("voltage", plan["passive_plan"]["argv"])
            return [r for r in plan["steps"] if r["id"] == "selected_hwmon_voltage"]

        self.assertEqual(selected(), [])
        self.assertEqual(selected("hwmon0", 0)[0]["status"], "unsupported")
        for schema, unit in ((True, "millivolt"), (1, "volt")):
            self.cap["contracts"][key] = {"schema": schema, "unit": unit,
                                           "scope": "explicit_sensor_channel_only"}
            self.assertNotIn("argv", selected("hwmon0", 0)[0])
        self.cap["contracts"][key] = {"schema": 1, "unit": "millivolt",
                                       "scope": "explicit_sensor_channel_only"}
        row, = selected("hwmon0", 0)
        self.assertEqual(row["argv"], ["eld-engine", "hwmon", "voltage", "--sensor",
                                       "hwmon0", "--channel", "0"])
        self.assertEqual(row["rail_health"], "not_assessed")
        self.assertEqual(row["max_stdout_bytes"], 4096)
        for sensor, channel in (("hwmon0", None), (None, 0), ("hwmon01", 0),
                                ("../hwmon0", 0), ("hwmon0", True), ("hwmon0", 33)):
            with self.subTest(sensor=sensor, channel=channel), self.assertRaises(ValueError):
                selected(sensor, channel)

    def test_block_counter_preview_requires_explicit_selection_and_capability(self):
        key = "passive_block_io_counters"
        def selected(device=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json", block_device=device)
            self.assertEqual(plan["execution"], "none")
            self.assertEqual(plan["hardware_availability"], "not_checked")
            self.assertNotIn("block-stats", plan["passive_plan"]["argv"])
            return [row for row in plan["steps"] if row["id"] == "selected_block_io_counters"]

        self.assertEqual(selected(), [])
        self.assertEqual(selected("nvme0n1")[0]["status"], "unsupported")
        for schema, scope in ((True, "block_layer_counters_only"), (1, "throughput")):
            self.cap["contracts"][key] = {"schema": schema, "scope": scope}
            self.assertNotIn("argv", selected("nvme0n1")[0])
        self.cap["contracts"][key] = {"schema": 1, "scope": "block_layer_counters_only"}
        row, = selected("nvme0n1")
        self.assertEqual(row["argv"], ["eld-engine", "storage", "block-stats", "--device", "nvme0n1"])
        self.assertEqual(row["max_stdout_bytes"], 4096)
        self.assertEqual(row["throughput"], "not_assessed")
        self.assertEqual(row["device_continuity"], "not_assessed")
        for bad in (True, "/dev/sda", "../sda", "-a", "a" * 33):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                selected(bad)

    def test_sata_preview_is_explicit_and_selects_readonly_command(self):
        key = "passive_sata_link_speed"
        def selected(link=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json", sata_link=link)
            self.assertEqual(plan["execution"], "none")
            self.assertEqual(plan["hardware_availability"], "not_checked")
            self.assertNotIn("sata-link", plan["passive_plan"]["argv"])
            return [row for row in plan["steps"] if row["id"] == "selected_sata_link"]

        self.assertEqual(selected(), [])
        self.assertEqual(selected("link1.0")[0]["status"], "unsupported")
        self.cap["contracts"][key] = {"schema": True, "scope": "libata_sysfs_attributes_only"}
        self.assertNotIn("argv", selected("link1.0")[0])
        self.cap["contracts"][key] = {"schema": 1, "scope": "libata_sysfs_attributes_only"}
        row, = selected("link1.0")
        self.assertEqual(row["argv"], ["eld-engine", "storage", "sata-link", "--link", "link1.0"])
        self.assertEqual(row["max_stdout_bytes"], 4096)
        self.assertEqual(row["throughput"], "not_assessed")
        self.assertEqual(row["drive_health"], "not_assessed")
        for bad in (True, "link01", "link4294967296", "../link1", "sda"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                selected(bad)

    def test_thermal_cooling_preview_is_explicit_and_scope_gated(self):
        key = "passive_thermal_cooling_state"
        def thermal(device=None):
            p = preview(self.cap, self.run_id, "/tmp/new-run/result.json", cooling_device=device)
            self.assertEqual(p["execution"], "none")
            self.assertEqual(p["hardware_availability"], "not_checked")
            self.assertNotIn("cooling", p["passive_plan"]["argv"])
            return [r for r in p["steps"] if r["id"] == "selected_thermal_cooling_state"]

        self.assertEqual(thermal(), [])
        self.assertEqual(thermal("cooling_device0")[0]["status"], "unsupported")
        for row in ({"schema": True, "scope": "explicit_cooling_device_only"},
                    {"schema": 1, "scope": "thermal_zone"}):
            self.cap["contracts"][key] = row
            self.assertNotIn("argv", thermal("cooling_device0")[0])
        self.cap["contracts"][key] = {"schema": 1, "scope": "explicit_cooling_device_only"}
        row, = thermal("cooling_device9999999")
        self.assertEqual(row["argv"], ["eld-engine", "thermal", "cooling", "--device",
                                       "cooling_device9999999"])
        self.assertEqual(row["max_stdout_bytes"], 4096)
        self.assertEqual(row["physical_cooling"], "not_assessed")
        for bad in (True, "cooling_device00", "cooling_device10000000", "../cooling_device0", "thermal_zone0"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                thermal(bad)

    def test_usb_link_requires_explicit_canonical_target_and_compatible_contract(self):
        def step(device=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json", usb_device=device)
            self.assertEqual(result["execution"], "none")
            self.assertEqual(result["hardware_availability"], "not_checked")
            self.assertNotIn("usb", result["passive_plan"]["argv"])
            return [row for row in result["steps"] if row["id"] == "selected_usb_device_link"]

        self.assertEqual(step(), [])
        self.assertEqual(step("1-3.2"), [{"id": "selected_usb_device_link", "status": "unsupported"}])
        cap = {"schema": 1, "scope": "kernel_reported_speed_only"}
        self.cap["contracts"]["passive_usb_device_link"] = cap
        planned, = step("1-3.2")
        self.assertEqual(planned["argv"], ["eld-engine", "usb", "link", "--device", "1-3.2"])
        self.assertEqual(planned["max_stdout_bytes"], 4096)
        self.assertEqual(planned["throughput"], "not_assessed")
        for incompatible in ({"schema": True, "scope": cap["scope"]},
                             {"schema": 2, "scope": cap["scope"]},
                             {"schema": 1, "scope": "throughput"}):
            self.cap["contracts"]["passive_usb_device_link"] = incompatible
            self.assertEqual(step("1-3.2")[0]["status"], "unsupported")
        for bad in (True, "usb1", "1-3:1.0", "../1-3", "01-3", "1-0", "1-65536", "1-3\n"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                step(bad)

    def test_i2c_preview_requires_exact_metadata_contract_and_selected_bus(self):
        def step(bus=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json", i2c_bus=bus)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("i2c", result["passive_plan"]["argv"])
            return [row for row in result["steps"] if row["id"] == "selected_i2c_adapter"]

        self.assertEqual(step(), [])
        self.assertEqual(step(0)[0]["status"], "unsupported")
        cap = {"schema": 1, "scope": "logical_adapter_metadata_only"}
        self.cap["contracts"]["passive_i2c_adapter_label"] = cap
        planned, = step(0)
        self.assertEqual(planned["argv"], ["eld-engine", "i2c", "adapter", "--bus", "0"])
        self.assertEqual(planned["bus_probe"], "not_planned")
        cap["schema"] = True
        self.assertEqual(step(0)[0]["status"], "unsupported")
        for bad in (True, -1, 2**32):
            with self.assertRaises(ValueError):
                step(bad)

    def test_aspm_policy_preview_is_explicit_and_never_per_link(self):
        key = "passive_pcie_aspm_policy"
        contract = {"schema": 1, "scope": "global_sysfs_setting_only"}

        def steps(request=False):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json", pcie_aspm_policy=request)
            self.assertEqual(plan["execution"], "none")
            self.assertNotIn("aspm-policy", plan["passive_plan"]["argv"])
            return [r for r in plan["steps"] if r["id"] == "global_pcie_aspm_policy"]

        self.assertEqual(steps(), [])
        with self.assertRaises(ValueError):
            steps(1)
        for invalid in (None, {**contract, "schema": True}, {**contract, "scope": "per_link"}):
            self.cap["contracts"][key] = invalid
            self.assertEqual(steps(True), [{"id": "global_pcie_aspm_policy", "status": "unsupported"}])
        self.cap["contracts"][key] = contract
        planned, = steps(True)
        self.assertEqual(planned["argv"], ["eld-engine", "pcie", "aspm-policy"])
        self.assertEqual(planned["max_stdout_bytes"], 2048)
        self.assertEqual(planned["link_state"], "not_assessed")
        self.assertEqual(planned["state_change"], "none")

    def test_pci_power_state_preview_requires_one_explicit_bdf_and_exact_scope(self):
        key = "passive_pci_power_state"
        contract = {"schema": 1, "scope": "kernel_reported_d_state_only"}
        bdf = "0000:01:00.0"

        def steps(device=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           pci_power_state_device=device)
            self.assertEqual(plan["execution"], "none")
            self.assertEqual(plan["hardware_availability"], "not_checked")
            self.assertNotIn("power-state", plan["passive_plan"]["argv"])
            return [row for row in plan["steps"] if row["id"] == "selected_pci_power_state"]

        self.assertEqual(steps(), [])
        for device in ("../device", "0000:01:00.9", True):
            with self.subTest(device=device), self.assertRaises(ValueError):
                steps(device)
        for bad in (None, {**contract, "schema": True}, {**contract, "scope": "all_devices"},
                    {**contract, "extra": "unknown"}):
            self.cap["contracts"][key] = bad
            self.assertEqual(steps(bdf), [{"id": "selected_pci_power_state", "status": "unsupported"}])
        self.cap["contracts"][key] = contract
        self.assertEqual(steps(), [])
        self.assertEqual(steps(bdf), [{
            "id": "selected_pci_power_state", "status": "planned",
            "argv": ["eld-engine", "pcie", "power-state", "--device", bdf],
            "scope": "standalone_readonly", "max_stdout_bytes": 2048,
            "power_draw": "not_assessed", "state_change": "none",
        }])

    def test_d3cold_policy_preview_does_not_claim_current_state(self):
        key = "passive_pci_d3cold_policy"
        contract = {"schema": 1, "scope": "kernel_policy_bit_only"}
        bdf = "0000:01:00.0"

        def steps(device=None):
            plan = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                           pci_d3cold_policy_device=device)
            self.assertEqual(plan["execution"], "none")
            self.assertEqual(plan["hardware_availability"], "not_checked")
            self.assertNotIn("d3cold-policy", plan["passive_plan"]["argv"])
            return [row for row in plan["steps"] if row["id"] == "selected_pci_d3cold_policy"]

        self.assertEqual(steps(), [])
        for device in ("../device", "0000:01:00.9", True):
            with self.subTest(device=device), self.assertRaises(ValueError):
                steps(device)
        for bad in (None, {**contract, "schema": True}, {**contract, "scope": "current_d_state"},
                    {**contract, "extra": "unknown"}):
            self.cap["contracts"][key] = bad
            self.assertEqual(steps(bdf), [{"id": "selected_pci_d3cold_policy", "status": "unsupported"}])
        self.cap["contracts"][key] = contract
        self.assertEqual(steps(), [])
        self.assertEqual(steps(bdf), [{
            "id": "selected_pci_d3cold_policy", "status": "planned",
            "argv": ["eld-engine", "pcie", "d3cold-policy", "--device", bdf],
            "scope": "standalone_readonly", "max_stdout_bytes": 2048,
            "power_state": "not_assessed", "power_draw": "not_assessed", "state_change": "none",
        }])

    def test_thp_policy_is_opt_in_and_requires_matching_global_scope(self):
        def step(requested=False):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             thp_policy=requested)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("thp-policy", result["passive_plan"]["argv"])
            return [row for row in result["steps"] if row["id"] == "global_thp_policy"]

        self.assertEqual(step(), [])
        self.assertEqual(step(True)[0]["status"], "unsupported")
        cap = {"schema": 1, "scope": "all_allocations"}
        self.cap["contracts"]["passive_thp_policy"] = cap
        self.assertEqual(step(True)[0]["status"], "unsupported")
        cap["scope"] = "global_sysfs_settings_only"
        planned, = step(True)
        self.assertEqual(planned["argv"], ["eld-engine", "memory", "thp-policy"])
        self.assertEqual(planned["max_stdout_bytes"], 4096)
        self.assertEqual(planned["allocation"], "not_assessed")
        with self.assertRaises(ValueError):
            step(1)

    def test_rdma_preview_requires_both_explicit_selectors_and_compatible_contract(self):
        def step(device=None, port=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             rdma_device=device, rdma_port=port)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("rdma-port", result["passive_plan"]["argv"])
            return [s for s in result["steps"] if s["id"] == "selected_rdma_port"]

        self.assertEqual(step(), [])
        self.assertEqual(step("mlx5_0", 1)[0]["status"], "unsupported")
        scopes = self.cap["contracts"]
        scopes["passive_rdma_port"] = {"schema": True, "scope": "explicit_local_port_only"}
        self.assertEqual(step("mlx5_0", 1)[0]["status"], "unsupported")
        scopes["passive_rdma_port"]["schema"] = 1
        planned, = step("mlx5_0", 1)
        self.assertEqual(planned["argv"], ["eld-engine", "fabric", "rdma-port", "--device",
                                          "mlx5_0", "--port", "1"])
        self.assertEqual(planned["max_stdout_bytes"], 4096)
        self.assertEqual(planned["throughput"], "not_assessed")
        for d, n in (("mlx5_0", None), (None, 1), ("../a", 1), ("a", True), ("a", 2**32)):
            with self.subTest(device=d, port=n), self.assertRaises(ValueError):
                step(d, n)

    def test_throttle_preview_requires_selected_cpu_and_exact_scope(self):
        def step(cpu=None):
            out = preview(self.cap, self.run_id, "/tmp/new-run/result.json", throttle_cpu=cpu)
            self.assertEqual(out["execution"], "none")
            self.assertNotIn("throttle", out["passive_plan"]["argv"])
            return [row for row in out["steps"] if row["id"] == "selected_cpu_throttle"]

        self.assertEqual(step(), [])
        self.assertEqual(step(0)[0]["status"], "unsupported")
        row = {"schema": True, "scope": "explicit_logical_cpu_only"}
        self.cap["contracts"]["passive_cpu_thermal_throttle"] = row
        self.assertEqual(step(0)[0]["status"], "unsupported")
        row["schema"] = 1
        row["scope"] = "all_cpus"
        self.assertEqual(step(0)[0]["status"], "unsupported")
        row["scope"] = "explicit_logical_cpu_only"
        planned, = step(0)
        self.assertEqual(planned["argv"], ["eld-engine", "thermal", "throttle", "--cpu", "0"])
        self.assertEqual(planned["max_stdout_bytes"], 4096)
        self.assertEqual(step(), [])
        for cpu in (-1, 10_000_000, True, "0"):
            with self.subTest(cpu=cpu), self.assertRaises(ValueError):
                step(cpu)

    def test_accelerator_preview_is_optional_and_requires_both_exact_contracts(self):
        def step(requested):
            out = preview(self.cap, self.run_id, "/tmp/new-run/result.json", accelerator_correlation=requested)
            self.assertEqual(out["execution"], "none")
            self.assertNotIn("accelerator", out["passive_plan"]["argv"])
            return [row for row in out["steps"] if row["id"] == "accelerator_pci_correlation"]

        self.assertEqual(step(False), [])
        self.assertEqual(step(True)[0]["status"], "unsupported")
        contracts = self.cap["contracts"]
        contracts["passive_accelerator_inventory"] = {"schema": 1, "scope": "pci_class_metadata_only"}
        contracts["passive_accelerator_interfaces"] = {"schema": True, "scope": "kernel_registration_only"}
        self.assertEqual(step(True)[0]["status"], "unsupported")
        contracts["passive_accelerator_interfaces"]["schema"] = 1
        planned, = step(True)
        self.assertEqual(planned["captures"], [
            {"argv": ["eld-engine", "accelerator", "inventory"], "max_stdout_bytes": 1048576},
            {"argv": ["eld-engine", "accelerator", "interfaces"], "max_stdout_bytes": 262144},
        ])
        self.assertEqual(planned["next_device_action"], "not_planned")
        self.assertEqual(step(False), [])

    def test_nic_pci_preview_requires_an_explicit_interface_and_compatible_scope(self):
        def planned(interface=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             network_pci_interface=interface)
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("pci-device", result["passive_plan"]["argv"])
            return [row for row in result["steps"] if row["id"] == "selected_nic_pci_device"]

        self.assertEqual(planned(), [])
        self.assertEqual(planned("eth0")[0]["status"], "unsupported")
        contracts = self.cap["contracts"]
        contracts["passive_network_pci_device"] = {"schema": True, "scope": "explicit_interface_only"}
        self.assertEqual(planned("eth0")[0]["status"], "unsupported")
        contracts["passive_network_pci_device"] = {"schema": 1, "scope": "discover_all"}
        self.assertEqual(planned("eth0")[0]["status"], "unsupported")
        contracts["passive_network_pci_device"]["scope"] = "explicit_interface_only"
        self.assertEqual(planned("eth0"), [{
            "id": "selected_nic_pci_device", "status": "planned",
            "argv": ["eld-engine", "network", "pci-device", "--interface", "eth0"],
            "scope": "standalone_readonly", "max_stdout_bytes": 4096, "followup": "not_planned",
        }])
        self.assertEqual(planned(), [])
        with self.assertRaisesRegex(ValueError, "invalid requested PCI mapping interface"):
            planned("../eth0")

    def test_kernel_taint_is_separately_opt_in(self):
        def state(requested):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json", kernel_taint=requested)
            self.assertNotIn("taint", result["passive_plan"]["argv"])
            self.assertEqual(result["hardware_availability"], "not_checked")
            return next(row for row in result["steps"] if row["id"] == "kernel_taint")

        self.assertEqual(state(False)["status"], "not_requested")
        self.assertEqual(state(True)["status"], "unsupported")
        self.cap["contracts"]["passive_kernel_taint"] = {"schema": 1, "scope": "foreign_kernel"}
        self.assertEqual(state(True)["status"], "unsupported")
        self.cap["contracts"]["passive_kernel_taint"]["scope"] = "current_kernel_only"
        self.assertEqual(state(True), {"id": "kernel_taint", "status": "planned",
                                       "argv": ["eld-engine", "kernel", "taint"],
                                       "scope": "standalone_readonly", "root_cause": "not_assessed"})
        with self.assertRaisesRegex(ValueError, "invalid kernel taint request"):
            state("true")

    def test_cpufreq_preview_requires_explicit_selector_and_contract(self):
        def make(policy=None):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             cpufreq_policy=policy)
            step = next(row for row in result["steps"] if row["id"] == "selected_cpufreq_policy")
            self.assertEqual(result["execution"], "none")
            self.assertNotIn("--policy", result["passive_plan"]["argv"])
            return step

        self.assertEqual(make()["status"], "not_requested")
        self.assertEqual(make("policy0")["status"], "unsupported")
        self.cap["contracts"]["passive_cpufreq_policy"] = {
            "schema": True, "scope": "explicit_policy_only", "unit": "kHz",
        }
        self.assertEqual(make("policy0")["status"], "unsupported")
        self.cap["contracts"]["passive_cpufreq_policy"]["schema"] = 1
        self.assertEqual(make("policy0"), {
            "id": "selected_cpufreq_policy", "status": "planned",
            "argv": ["eld-engine", "cpufreq", "policy", "--policy", "policy0"],
            "scope": "standalone_readonly", "throttling": "not_assessed",
        })
        with self.assertRaisesRegex(ValueError, "invalid requested CPU frequency policy"):
            make("../policy0")

    def test_pressure_series_requires_both_contracts(self):
        cap = {"capabilities_schema_version": 1, "os_target": "linux", "contracts": {
            "passive_qualification": {"observation_schema": 1, "evidence_schema": 1,
                                      "run_id": "hex32", "max_evidence_bytes": 1048576},
            "pressure_series": {"schema": 1, "max_samples": 8, "max_gap_ms": 1000,
                                "qualification_flag": "--pressure-series-samples"},
        }}

        def run(**options):
            from plan_board_bringup import preview
            result = preview(cap, "f" * 32, "/tmp/controller-owned/report.json", **options)
            step = next(s for s in result["steps"] if s["id"] == "selected_pressure_series")
            self.assertEqual(result["execution"], "none")
            return step, result["passive_plan"]["argv"]

        self.assertEqual(run()[0]["status"], "not_requested")
        args = dict(pressure_samples=2, pressure_gap_ms=100)
        step, argv = run(**args)
        self.assertEqual(step["status"], "unsupported")
        self.assertNotIn("--pressure-series-samples", argv)
        cap["contracts"]["passive_system_health"] = {"schema": 1, "flag": "--include-system-health"}
        step, argv = run(**args)
        self.assertEqual((step["status"], step["sample_count"], step["requested_gap_ms"]),
                         ("planned", 2, 100))
        self.assertEqual(argv[-5:], ["--pressure-series-samples", "2", "--pressure-series-gap-ms",
                                     "100", "--include-system-health"])
        with self.assertRaisesRegex(ValueError, "bounded pressure"):
            run(pressure_samples=2)

    def test_old_binary_runs_inventory_without_assuming_hardware(self):
        result = self.check("0000:01:00.0=8086:1234", "mc0")
        self.assertEqual(result["execution"], "none")
        self.assertEqual(result["hardware_availability"], "not_checked")
        statuses = {r["id"]: r["status"] for r in result["steps"]}
        self.assertEqual(statuses["inventory"], "planned")
        self.assertEqual(statuses["selected_edac"], "unsupported")
        self.assertEqual(statuses["expected_pcie"], "unsupported")
        self.assertEqual(statuses["network_peer"], "skipped")
        self.assertEqual(len(result["passive_plan"]["argv"]), 6)

    def test_explicit_supported_features_remain_passive(self):
        self.cap["contracts"].update(
            passive_edac_health={"schema": 1, "flag": "--edac-controller", "scope": "selected_snapshot"},
            passive_pcie_expectation={"schema": 1, "flag": "--require-pcie"},
        )
        result = self.check("0000:01:00.0", "mc3")
        self.assertEqual(result["passive_plan"]["argv"][6:],
                         ["--require-pcie", "0000:01:00.0", "--edac-controller", "mc3"])
        self.assertEqual(self.check()["steps"][3]["status"], "not_requested")
        with self.assertRaises(ValueError):
            self.check("0000:01:00.0", "../mc3")

    def test_explicit_nic_and_nvme_are_only_in_plan_with_capability(self):
        def bringup(**kwargs):
            return preview(self.cap, self.run_id, "/tmp/new-run/result.json", **kwargs)

        opts = dict(network_interface="eth0", network_sample_ms=100, nvme_controller="nvme0")
        unavailable = bringup(**opts)
        statuses = {r["id"]: r["status"] for r in unavailable["steps"]}
        self.assertEqual((statuses["selected_nic"], statuses["selected_nvme"]), ("unsupported", "unsupported"))
        self.assertEqual(len(unavailable["passive_plan"]["argv"]), 6)
        self.cap["contracts"].update(
            passive_nvme_controller={"schema": 1, "flag": "--nvme-controller",
                                     "scope": "selected_sysfs_attributes_only"},
            passive_network_health={"schema": 1, "qualification_flag": "--network-health-sample-ms",
                                    "max_sample_wait_ms": 2000},
        )
        advertised = bringup(**opts)
        self.assertEqual(advertised["passive_plan"]["argv"][-6:],
                         ["--network-interface", "eth0", "--network-health-sample-ms", "100",
                          "--nvme-controller", "nvme0"])
        unrequested = {r["id"]: r["status"] for r in bringup()["steps"]}
        self.assertEqual((unrequested["selected_nic"], unrequested["selected_nvme"]),
                         ("not_requested", "not_requested"))
        with self.assertRaises(ValueError):
            bringup(network_sample_ms=100)
        with self.assertRaises(ValueError):
            bringup(nvme_controller="nvme0n1")


    def test_mmc_capability_is_explicit_and_opt_in(self):
        def make(**options):
            return preview(self.cap, self.run_id, "/tmp/new-run/result.json", **options)

        def state(result):
            return next(r["status"] for r in result["steps"] if r["id"] == "selected_mmc")

        self.assertEqual(state(make()), "not_requested")
        self.assertEqual(state(make(mmc_card="mmc0:000a")), "unsupported")
        self.assertNotIn("--mmc-card", make(mmc_card="mmc0:000a")["passive_plan"]["argv"])
        self.cap["contracts"]["passive_mmc_health"] = {
            "schema": 1, "flag": "--mmc-card", "scope": "cached_sysfs_only",
        }
        result = make(mmc_card="mmc0:000a")
        self.assertEqual(state(result), "planned")
        self.assertEqual(result["passive_plan"]["argv"][-2:], ["--mmc-card", "mmc0:000a"])
        with self.assertRaisesRegex(ValueError, "invalid requested MMC"):
            make(mmc_card="mmcblk0")


    def test_thermal_preview_states_and_kernel_value_scope(self):
        def make(wait):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             thermal_sample_ms=wait)
            row = next(r for r in result["steps"] if r["id"] == "selected_thermal_window")
            return result, row

        self.assertEqual(make(None)[1]["status"], "not_requested")
        self.assertEqual(make(5)[1]["status"], "unsupported")
        self.cap["contracts"]["passive_thermal_window"] = {
            "schema": 1, "qualification_flag": "--thermal-sample-ms", "max_sample_wait_ms": 10,
        }
        self.assertEqual(make(11)[1]["status"], "unsupported")
        result, selected = make(5)
        self.assertEqual(result["execution"], "none")
        self.assertEqual(result["passive_plan"]["argv"][-2:], ["--thermal-sample-ms", "5"])
        self.assertEqual(selected, {"id": "selected_thermal_window", "status": "planned",
                                   "requested_ms": 5, "reading_scope": "kernel_reported",
                                   "sensor_provenance": "not_verified"})
        for bad in (True, 0, 2001):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid requested thermal"):
                make(bad)


    def test_selected_pcie_health_does_not_claim_an_observation(self):
        def make(device):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             pcie_health_device=device)
            step = next(r for r in result["steps"] if r["id"] == "selected_pcie_health")
            return result, step

        self.assertEqual(make(None)[1]["status"], "not_requested")
        self.assertEqual(make("0000:01:00.0")[1]["status"], "unsupported")
        self.cap["contracts"]["passive_pcie_health"] = {"schema": 1, "max_sample_wait_ms": 2000}
        previewed, selected = make("0000:01:00.0")
        self.assertEqual(previewed["execution"], "none")
        self.assertEqual(previewed["hardware_availability"], "not_checked")
        self.assertEqual(previewed["passive_plan"]["argv"][-2:],
                         ["--pcie-health-device", "0000:01:00.0"])
        self.assertEqual(selected, {"id": "selected_pcie_health", "status": "planned",
                                   "device": "0000:01:00.0", "scope": "single_passive_snapshot",
                                   "hardware_authenticity": "not_verified"})
        with self.assertRaisesRegex(ValueError, "invalid requested PCIe health"):
            make("pci0000:01")


    def test_pcie_window_preview_does_not_fall_back_to_single_snapshot(self):
        device = "0000:01:00.0"
        self.cap["contracts"]["passive_pcie_health"] = {"schema": 1, "max_sample_wait_ms": 10}

        def make(wait, selected=device):
            result = preview(self.cap, self.run_id, "/tmp/new-run/result.json",
                             pcie_health_device=selected, pcie_health_sample_ms=wait)
            row = next(r for r in result["steps"] if r["id"] == "selected_pcie_health")
            return result, row

        planned, row = make(10)
        self.assertEqual(row, {"id": "selected_pcie_health", "status": "planned",
                               "device": device, "scope": "two_passive_snapshots",
                               "hardware_authenticity": "not_verified", "requested_ms": 10})
        self.assertEqual(planned["passive_plan"]["argv"][-4:],
                         ["--pcie-health-device", device, "--pcie-health-sample-ms", "10"])
        unsupported, row = make(11)
        self.assertEqual(row["status"], "unsupported")
        self.assertNotIn("--pcie-health-device", unsupported["passive_plan"]["argv"])
        for bad, selected in ((True, device), (0, device), (2001, device), (5, None)):
            with self.subTest(bad=bad, selected=selected), self.assertRaises(ValueError):
                make(bad, selected)
