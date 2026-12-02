"""Exercise plan and evidence correlation with a trusted, locally built Engine."""
import argparse
from copy import deepcopy
import hashlib
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_hub_evidence import (  # noqa: E402
    parse, read_bounded, verify, verify_numa_inventory, verify_pressure_snapshot,
)
from check_boot_uptime import verify as verify_boot_uptime  # noqa: E402
from check_cpufreq_policy_evidence import verify as verify_cpufreq  # noqa: E402
from check_memory_capacity_evidence import verify as verify_memory_capacity  # noqa: E402
from plan_board_bringup import preview as bringup_preview  # noqa: E402
from plan_hub_passive import plan  # noqa: E402


def invoke(binary, *args):
    return subprocess.run([str(binary), *args], check=True, capture_output=True,
                          timeout=15).stdout


def smoke_baseline_capture(binary, directory):
    """Verify the minimal on-board procedure via the offline verifier CLI."""
    token = secrets.token_hex(16)
    evidence = Path(directory) / "baseline-evidence.json"
    stdout = Path(directory) / "baseline-stdout.json"
    stdout.write_bytes(invoke(binary, "qualify", "passive", "--run-id", token,
                              "--evidence-json", str(evidence)))
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_hub_evidence.py"
    args = [sys.executable, "-B", str(checker), "--evidence", str(evidence),
            "--stdout", str(stdout), "--run-id", token]
    result = parse(invoke(*args))
    if result != {"status": "correlated", "run_id": token,
                  "evidence_bytes": evidence.stat().st_size,
                  "sha256": hashlib.sha256(read_bounded(evidence)).hexdigest(),
                  "hardware_authenticity": "not_verified"}:
        raise ValueError("unexpected baseline evidence correlation")
    wrong_token = ("0" if token[0] != "0" else "1") + token[1:]
    refused = subprocess.run([*args[:-1], wrong_token], capture_output=True, timeout=15)
    if refused.returncode != 1 or refused.stdout or b"run ID mismatch" not in refused.stderr:
        raise ValueError("baseline checker accepted an unrelated run ID")


def smoke_vmstat_capture(binary, directory, cap):
    scope = "system_wide_vm_event_counters"
    if cap["contracts"].get("passive_vmstat_reclaim") != {"schema": 1, "scope": scope}:
        raise ValueError("vmstat capabilities differ from the capture contract")
    report = Path(directory) / "vmstat.json"
    raw = invoke(binary, "memory", "vmstat")
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_vmstat_evidence.py"
    argv = [sys.executable, "-B", str(checker), "--report", str(report),
            "--expected-sha256", digest]
    receipt = parse(invoke(*argv))
    if receipt != {"schema_version": 1, "kind": "offline_vmstat_report_check",
                   "report_sha256": digest, "scope": scope, "counters": parse(raw)["counters"],
                   "boot_continuity": "not_verified", "rate": "not_assessed",
                   "device_sampled": False}:
        raise ValueError("unexpected VM counter evidence receipt")
    report.write_bytes(raw + b" ")
    rejected = subprocess.run(argv, capture_output=True, timeout=15)
    if rejected.returncode != 1 or rejected.stdout or b"differs from selected SHA-256" not in rejected.stderr:
        raise ValueError("VM snapshot checker accepted changed bytes")


def smoke_vmstat_window(binary, directory, cap):
    if cap["contracts"].get("passive_vmstat_window") != {"schema": 1, "max_sample_wait_ms": 2000}:
        raise ValueError("vmstat capabilities differ from the window contract")
    path = Path(directory)
    capabilities = path / "vmstat-window-capabilities.json"
    raw_capabilities = invoke(binary, "capabilities")
    capabilities.write_bytes(raw_capabilities)
    plan_script = Path(__file__).resolve().parents[1] / "scripts" / "plan_board_bringup.py"
    inactive = path / "not-created-by-window-preview.json"
    plan = parse(invoke(sys.executable, "-B", str(plan_script),
                        "--capabilities", str(capabilities),
                        "--capabilities-sha256", hashlib.sha256(raw_capabilities).hexdigest(),
                        "--evidence-path", str(inactive), "--run-id", secrets.token_hex(16),
                        "--vmstat-window-ms", "25"))
    step, = [s for s in plan["steps"] if s["id"] == "selected_vmstat_window"]
    if (inactive.exists() or plan["execution"] != "none" or step != {
            "id": "selected_vmstat_window", "status": "planned", "scope": "standalone_readonly",
            "argv": ["eld-engine", "memory", "vmstat-window", "--sample-ms", "25"],
            "max_stdout_bytes": 4096, "rate": "not_assessed", "workload_execution": "none",
            "requested_wait_ms": 25}):
        raise ValueError("VM window preview differs from approved passive scope")
    report = path / "vmstat-window.json"
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("VM window output exceeded its planned byte bound")
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_vmstat_window.py"
    argv = [sys.executable, "-B", str(checker), "--report", str(report),
            "--expected-sha256", digest]
    window = parse(raw)
    if window["requested_wait_ms"] != 25:
        raise ValueError("VM counter window did not preserve the requested interval")
    if parse(invoke(*argv)) != {"schema_version": 1, "kind": "offline_vmstat_window_check",
                                "report_sha256": digest, "window": window, "boot_continuity": "not_verified",
                                "rate": "not_assessed", "device_sampled": False}:
        raise ValueError("unexpected offline VM counter window receipt")
    report.write_bytes(raw + b" ")
    rejected = subprocess.run(argv, capture_output=True, timeout=15)
    if rejected.returncode != 1 or rejected.stdout or b"differs from selected SHA-256" not in rejected.stderr:
        raise ValueError("VM window checker accepted changed bytes")


def smoke_network_queue_steering(binary, directory, cap):
    if cap["contracts"].get("passive_network_queue_steering") != {
            "schema": 1, "scope": "explicit_queue_only", "max_mask_bits": 4096}:
        raise ValueError("network queue steering capability differs from its capture contract")
    interface, queue = "lo", "tx-4294967295"
    target = Path("/sys/class/net") / interface / "queues" / queue
    if target.exists() or target.is_symlink():
        raise ValueError("test queue unexpectedly exists")
    folder = Path(directory)
    cap_file = folder / "steering-capabilities.json"
    cap_raw = invoke(binary, "capabilities")
    cap_file.write_bytes(cap_raw)
    planner = Path(__file__).resolve().parents[1] / "scripts" / "plan_board_bringup.py"
    inactive = folder / "not-created-by-steering-preview.json"
    planned = parse(invoke(sys.executable, "-B", str(planner), "--capabilities", str(cap_file),
                           "--capabilities-sha256", hashlib.sha256(cap_raw).hexdigest(),
                           "--evidence-path", str(inactive), "--run-id", secrets.token_hex(16),
                           "--steering-interface", interface, "--steering-queue", queue))
    step, = [x for x in planned["steps"] if x["id"] == "selected_network_queue_steering"]
    if (inactive.exists() or planned["execution"] != "none" or step != {
            "id": "selected_network_queue_steering", "status": "planned", "scope": "standalone_readonly",
            "interface": interface, "queue": queue, "max_stdout_bytes": 64*1024,
            "traffic_steering": "not_assessed",
            "argv": ["eld-engine", "network", "queue-steering", "--interface", interface, "--queue", queue]}):
        raise ValueError("unexpected queue steering preview")
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("queue steering report exceeds the preview limit")
    report = folder / "network-queue-steering-missing.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_network_queue_steering.py"
    cmd = [sys.executable, "-B", str(checker), "--report", str(report),
           "--expected-sha256", digest, "--interface", interface, "--queue", queue]
    if parse(invoke(*cmd)) != {
            "schema_version": 1, "kind": "offline_network_queue_steering_check",
            "interface": interface, "queue": queue, "report_sha256": digest,
            "result": {"status": "unavailable"},
            "hardware_identity": "not_verified", "traffic_steering": "not_assessed"}:
        raise ValueError("missing network queue must not return a zero mask")
    refused = subprocess.run([*cmd[:-1], "tx-4294967294"], capture_output=True, timeout=15)
    if refused.returncode != 1 or refused.stdout or b"selection" not in refused.stderr:
        raise ValueError("queue steering evidence accepted for an unrelated selection")


def smoke_irq_counts(binary, directory, cap):
    if cap["contracts"].get("passive_irq_counts") != {
            "schema": 1, "scope": "explicit_irq_only", "sample_relation": "single_proc_read",
            "max_cpu_columns": 4096}:
        raise ValueError("IRQ count capability differs from its capture contract")
    irq = (1 << 31) - 1
    target = Path("/proc/irq") / str(irq)
    if target.exists() or target.is_symlink():
        raise ValueError("test IRQ unexpectedly exists")
    folder = Path(directory)
    cap_file = folder / "irq-counts-capabilities.json"
    cap_raw = invoke(binary, "capabilities")
    cap_file.write_bytes(cap_raw)
    planner = Path(__file__).resolve().parents[1] / "scripts" / "plan_board_bringup.py"
    inactive = folder / "not-created-by-irq-counts-preview.json"
    planned = parse(invoke(sys.executable, "-B", str(planner), "--capabilities", str(cap_file),
                           "--capabilities-sha256", hashlib.sha256(cap_raw).hexdigest(),
                           "--evidence-path", str(inactive), "--run-id", secrets.token_hex(16),
                           "--irq-counts-number", str(irq)))
    step, = [x for x in planned["steps"] if x["id"] == "selected_irq_counts"]
    if (inactive.exists() or planned["execution"] != "none" or step != {
            "id": "selected_irq_counts", "status": "planned", "scope": "standalone_readonly",
            "irq": irq, "max_stdout_bytes": 256*1024, "rate": "not_calculated",
            "device_attribution": "not_assessed", "argv": ["eld-engine", "irq", "counts", "--irq", str(irq)]}):
        raise ValueError("unexpected IRQ count preview")
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("IRQ count report exceeds the preview limit")
    report = folder / "irq-counts-missing.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_irq_counts.py"
    cmd = [sys.executable, "-B", str(checker), "--report", str(report),
           "--expected-sha256", digest, "--irq", str(irq)]
    if parse(invoke(*cmd)) != {
            "schema_version": 1, "kind": "offline_irq_counts_check", "irq": irq,
            "report_sha256": digest, "result": {"status": "unavailable"},
            "kernel_identity": "not_verified", "device_attribution": "not_assessed",
            "rate": "not_calculated"}:
        raise ValueError("missing IRQ must not be mistaken for observed zero")
    refused = subprocess.run([*cmd[:-1], str(irq - 1)], capture_output=True, timeout=15)
    if refused.returncode != 1 or refused.stdout or b"selection" not in refused.stderr:
        raise ValueError("IRQ count evidence accepted for an unrelated selection")


def smoke_pcie_iommu(binary, directory, cap):
    if cap["contracts"].get("passive_pcie_iommu") != {
            "schema": 1, "scope": "one_kernel_group", "max_members": 1024}:
        raise ValueError("incorrect PCI IOMMU group contract")
    device = "ffff:ff:1f.7"
    target = Path("/sys/bus/pci/devices") / device
    if target.exists() or target.is_symlink():
        raise ValueError("test PCI function unexpectedly exists")
    report = Path(directory) / "iommu-missing.json"
    raw = invoke(binary, "pcie", "iommu", "--device", device)
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_pcie_iommu.py"
    cmd = [sys.executable, "-B", str(checker), "--report", str(report),
           "--expected-sha256", digest, "--device", device]
    if parse(invoke(*cmd)) != {"schema_version": 1, "kind": "offline_pcie_iommu_check",
            "device": device, "report_sha256": digest, "result": {"status": "unavailable"},
            "hardware_identity": "not_verified", "dma_isolation": "not_assessed"}:
        raise ValueError("missing PCI function must not claim an IOMMU group")


def smoke_pcie_irqs(binary, directory, cap):
    if cap["contracts"].get("passive_pcie_irqs") != {
            "schema": 1, "scope": "explicit_pci_function_only", "max_vectors": 1024}:
        raise ValueError("PCI IRQ capability differs from its capture contract")
    device = "ffff:ff:1f.7"
    target = Path("/sys/bus/pci/devices") / device
    if target.exists() or target.is_symlink():
        raise ValueError("test PCI function unexpectedly exists")
    folder = Path(directory)
    cap_file = folder / "pcie-irq-capabilities.json"
    cap_raw = invoke(binary, "capabilities")
    cap_file.write_bytes(cap_raw)
    planner = Path(__file__).resolve().parents[1] / "scripts" / "plan_board_bringup.py"
    inactive = folder / "not-created-by-pcie-irq-preview.json"
    planned = parse(invoke(sys.executable, "-B", str(planner), "--capabilities", str(cap_file),
                           "--capabilities-sha256", hashlib.sha256(cap_raw).hexdigest(),
                           "--evidence-path", str(inactive), "--run-id", secrets.token_hex(16),
                           "--pcie-irqs-device", device))
    step, = [x for x in planned["steps"] if x["id"] == "selected_pcie_irqs"]
    if (inactive.exists() or planned["execution"] != "none" or step != {
            "id": "selected_pcie_irqs", "status": "planned", "scope": "standalone_readonly",
            "device": device, "max_stdout_bytes": 48*1024, "routing_health": "not_assessed",
            "argv": ["eld-engine", "pcie", "irqs", "--device", device]}):
        raise ValueError("unexpected PCI IRQ preview")
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("PCI IRQ report exceeds the preview limit")
    report = folder / "pcie-irqs-missing.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_pcie_irqs.py"
    cmd = [sys.executable, "-B", str(checker), "--report", str(report),
           "--expected-sha256", digest, "--device", device]
    receipt = parse(invoke(*cmd))
    if receipt != {"schema_version": 1, "kind": "offline_pcie_irq_check", "device": device,
                   "report_sha256": digest, "result": {"status": "unavailable"},
                   "hardware_authenticity": "not_verified", "routing_health": "not_assessed"}:
        raise ValueError("an absent PCI function must not claim an IRQ label or vectors")
    rejected = subprocess.run([*cmd[:-1], "ffff:ff:1f.6"], capture_output=True, timeout=15)
    if rejected.returncode != 1 or rejected.stdout or b"selection" not in rejected.stderr:
        raise ValueError("PCI IRQ verifier accepted an unrelated device")


def smoke_irq_affinity(binary, directory, cap):
    if cap["contracts"].get("passive_irq_affinity") != {
            "schema": 1, "scope": "explicit_irq_only", "sample_relation": "separate_reads"}:
        raise ValueError("IRQ affinity capability differs from its capture contract")
    irq = (1 << 31) - 1
    target = Path("/proc/irq") / str(irq)
    if target.exists() or target.is_symlink():
        raise ValueError("test IRQ unexpectedly exists")
    path = Path(directory)
    cap_file = path / "irq-capabilities.json"
    cap_raw = invoke(binary, "capabilities")
    cap_file.write_bytes(cap_raw)
    planner = Path(__file__).resolve().parents[1] / "scripts" / "plan_board_bringup.py"
    inactive = path / "not-created-by-irq-preview.json"
    plan_data = parse(invoke(sys.executable, "-B", str(planner), "--capabilities", str(cap_file),
                             "--capabilities-sha256", hashlib.sha256(cap_raw).hexdigest(),
                             "--evidence-path", str(inactive), "--run-id", secrets.token_hex(16),
                             "--irq-affinity-number", str(irq)))
    step, = [s for s in plan_data["steps"] if s["id"] == "selected_irq_affinity"]
    if (inactive.exists() or plan_data["execution"] != "none" or step != {
            "id": "selected_irq_affinity", "status": "planned", "scope": "standalone_readonly",
            "irq": irq, "max_stdout_bytes": 240*1024, "routing_health": "not_assessed",
            "argv": ["eld-engine", "irq", "affinity", "--irq", str(irq)]}):
        raise ValueError("IRQ preview differs from the selected one-IRQ read-only scope")
    report = path / "irq-affinity.json"
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("IRQ report exceeds the planned stdout limit")
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_irq_affinity.py"
    argv = [sys.executable, "-B", str(checker), "--report", str(report),
            "--expected-sha256", digest, "--irq", str(irq)]
    receipt = parse(invoke(*argv))
    if receipt != {"schema_version": 1, "kind": "offline_irq_affinity_check", "irq": irq,
                   "report_sha256": digest, "result": {"status": "unavailable"},
                   "kernel_identity": "not_verified", "routing_health": "not_assessed",
                   "sample_relation": "separate_reads"}:
        raise ValueError("an absent IRQ must not be assigned a CPU list")
    rejected = subprocess.run([*argv[:-1], str(irq - 1)], capture_output=True, timeout=15)
    if rejected.returncode != 1 or rejected.stdout or b"selection" not in rejected.stderr:
        raise ValueError("IRQ checker accepted a different selector")


def smoke_missing(invoke_local, directory, cap):
    # Nonexistent targets only: never substitute a real interface or controller.
    nic = "eld" + secrets.token_hex(5)
    nvme = "nvme9999999"
    for target in (Path("/sys/class/net") / nic, Path("/sys/class/nvme") / nvme):
        if target.exists() or target.is_symlink():
            raise ValueError("test target unexpectedly exists")
    token = secrets.token_hex(16)
    output = Path(directory) / "evidence-missing-nic-nvme.json"
    preview = plan(cap, token, str(output), ["timeline"],
                   network_interface=nic, network_sample_ms=5, nvme_controller=nvme)
    stdout = invoke_local(*preview["argv"])
    saved = read_bounded(output)
    result = verify(saved, stdout, token, preview)
    if result["status"] != "correlated" or result["hardware_authenticity"] != "not_verified":
        raise ValueError("unexpected missing-device validation result")
    actual = parse(stdout)
    window = actual["network_health"]
    if (window["before"]["status"], window["after"]["status"], window["delta"]["status"],
            actual["nvme_health"]["status"], actual["nvme_health"]["smart_sampled"]) != (
                "unavailable", "unavailable", "not_comparable", "unavailable", False):
        raise ValueError("missing devices did not stay explicitly unavailable")
    for flag, alternate in (("--network-interface", "lo"), ("--network-health-sample-ms", "6"),
                            ("--nvme-controller", "nvme0")):
        other = deepcopy(preview)
        other["argv"][other["argv"].index(flag) + 1] = alternate
        try:
            verify(saved, stdout, token, other)
        except ValueError as exc:
            if "differs from trusted plan" not in str(exc):
                raise
        else:
            raise ValueError("device evidence matched a different trusted plan")
    return result


def smoke_selected_pcie(binary, directory, cap, device):
    token = secrets.token_hex(16)
    output = Path(directory) / "planned-pcie-window.json"
    planned = plan(cap, token, str(output), ["timeline"], pcie_health_device=device,
                   pcie_health_sample_ms=5)
    stdout = invoke(binary, *planned["argv"])
    saved = read_bounded(output)
    result = verify(saved, stdout, token, planned)
    record = parse(stdout)
    if (result["status"] != "correlated" or result["hardware_authenticity"] != "not_verified"
            or record["pcie_health"]["device"] != device):
        raise ValueError("unexpected PCIe comparison scope")
    other = deepcopy(planned)
    other["argv"][other["argv"].index("--pcie-health-sample-ms") + 1] = "6"
    try:
        verify(saved, stdout, token, other)
    except ValueError as exc:
        if "window differs from trusted plan" not in str(exc):
            raise
    else:
        raise ValueError("PCIe report was accepted for another sampling interval")
    print("Selected passive PCIe window and mismatched-plan refusal passed")


def smoke_standalone_mmc(binary, directory, card, expected_snapshot):
    snapshot = invoke(binary, "storage", "mmc-health", "--card", card)
    if parse(snapshot) != expected_snapshot:
        raise ValueError("standalone and qualification MMC observations differ")
    report = Path(directory) / "mmc-standalone.json"
    report.write_bytes(snapshot)
    digest = hashlib.sha256(snapshot).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_mmc_health_evidence.py"
    argv = [sys.executable, "-B", str(checker), "--report", str(report), "--card", card,
            "--expected-sha256", digest]
    result = parse(subprocess.run(argv, check=True, capture_output=True, timeout=15).stdout)
    expected = {
        "schema_version": 1, "kind": "offline_mmc_report_check", "card": card,
        "card_observation": "unavailable", "raw_field_states": {}, "report_sha256": digest,
        "digest_selection": "matched", "hardware_authenticity": "not_verified",
        "wear_assessment": "not_assessed", "device_sampled": False,
    }
    if result != expected:
        raise ValueError("standalone MMC report invented readings or provenance")
    report.write_bytes(snapshot + b" ")
    reject = subprocess.run(argv, capture_output=True, timeout=15)
    if reject.returncode != 1 or reject.stdout or b"differs from expected SHA-256" not in reject.stderr:
        raise ValueError("offline MMC checker did not reject changed report bytes")


def smoke_offline_amdgpu(binary, directory):
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_amdgpu_ras_evidence.py"
    for name, capture, counters in (
        ("decoded", "ce: 9007199254740993\nue: 0",
         {"corrected_errors": "9007199254740993", "uncorrected_errors": "0"}),
        ("unavailable", "Query currently inaccessible", {}),
    ):
        raw = invoke(binary, "accelerator", "amdgpu-ras-decode", "--capture-text", capture)
        report = Path(directory) / f"amd-ras-{name}.json"
        report.write_bytes(raw)
        receipt = parse(invoke(sys.executable, "-B", str(checker), "--report", str(report),
                               "--expected-sha256", hashlib.sha256(raw).hexdigest()))
        if (receipt["status"], receipt["counters"], receipt["device_attribution"],
                receipt["device_sampled"], receipt["digest_selection"]) != (
                name, counters, "not_present", False, "matched"):
            raise ValueError("synthetic AMDGPU report was not preserved by the offline checker")


def smoke_selected_cpufreq(binary, directory, cap, policy):
    token = secrets.token_hex(16)
    evidence = Path(directory) / "not-created-by-cpufreq-plan.json"
    planned = bringup_preview(cap, token, str(evidence), cpufreq_policy=policy)
    step = next(row for row in planned["steps"] if row["id"] == "selected_cpufreq_policy")
    argv = ["eld-engine", "cpufreq", "policy", "--policy", policy]
    if (step.get("status") != "planned" or step.get("argv") != argv
            or "--policy" in planned["passive_plan"]["argv"] or evidence.exists()):
        raise ValueError("selected CPU frequency policy is not supported by this capability capture")
    raw = invoke(binary, *argv[1:])
    digest = hashlib.sha256(raw).hexdigest()
    checked = verify_cpufreq(raw, policy, digest)
    if checked["throttling"] != "not_assessed" or checked["device_sampled"] is not False:
        raise ValueError("offline CPU frequency check claimed hardware sampling or throttling")
    try:
        verify_cpufreq(raw + b" ", policy, digest)
    except ValueError as exc:
        if "differs from selected SHA-256" not in str(exc):
            raise
    else:
        raise ValueError("edited CPU frequency data was accepted")
    print(f"Selected CPU frequency evidence correlated: {checked['status']} (not a health verdict)")


def smoke_selected_usb(binary, directory, cap, device):
    evidence = Path(directory) / "not-created-by-usb-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(evidence), usb_device=device)
    step, = [row for row in plan["steps"] if row["id"] == "selected_usb_device_link"]
    if (plan["execution"] != "none" or evidence.exists() or step["status"] != "planned"
            or step["argv"] != ["eld-engine", "usb", "link", "--device", device]):
        raise ValueError("USB check is unsupported or differs from the selected plan")
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("USB report exceeded the planned output size")
    report = Path(directory) / "selected-usb-link.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_usb_link_evidence.py"
    argv = [sys.executable, "-B", str(checker), "--report", str(report), "--device",
            device, "--expected-sha256", digest]
    result = parse(invoke(*argv))
    if (result["device"] != device or result["physical_identity_verified"] is not False
            or result["throughput_measured"] is not False):
        raise ValueError("unexpected USB report scope")
    for changed in ("device", "digest"):
        negative = argv.copy()
        if changed == "device":
            negative[-3] = "2-1" if device == "1-1" else "1-1"
        else:
            negative[-1] = ("0" if digest[0] != "0" else "1") + digest[1:]
        rejected = subprocess.run(negative, capture_output=True, timeout=15)
        expected = (b"unexpected report or device" if changed == "device"
                    else b"report differs from selected SHA-256")
        if rejected.returncode != 1 or rejected.stdout or expected not in rejected.stderr:
            raise ValueError(f"USB report accepted a different {changed}")
    print(f"Selected passive USB link evidence correlates: {result['status']} (throughput not measured)")


def smoke_selected_rdma(binary, directory, cap, device, port):
    output = Path(directory) / "not-created-by-rdma-plan.json"
    os_preview = bringup_preview(cap, secrets.token_hex(16), str(output),
                                 rdma_device=device, rdma_port=port)
    step, = [row for row in os_preview["steps"] if row["id"] == "selected_rdma_port"]
    selected = ["eld-engine", "fabric", "rdma-port", "--device", device, "--port", str(port)]
    if (os_preview["execution"] != "none" or output.exists() or step["status"] != "planned"
            or step["argv"] != selected or step["scope"] != "standalone_readonly"):
        raise ValueError("RDMA check is unsupported or differs from the selected plan")
    raw = invoke(binary, *selected[1:])
    if not 0 < len(raw) <= step["max_stdout_bytes"]:
        raise ValueError("RDMA report exceeded the planned output size")
    report = Path(directory) / "selected-rdma-port.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_passive_rdma_report.py"
    args = [sys.executable, "-B", str(checker), "--report", str(report), "--device",
            device, "--port", str(port), "--expected-sha256", digest]
    result = parse(invoke(*args))
    if (result["selection"] != {"device": device, "port": port}
            or result["report_sha256"] != digest or result["throughput_measured"] is not False
            or result["ethernet_line_rate"] != "not_assessed"):
        raise ValueError("unexpected RDMA receipt scope")
    for index, value, expected in (
            (-3, str(2 if port == 1 else 1), b"differs from expected selection"),
            (-1, ("0" if digest[0] != "0" else "1") + digest[1:], b"differs from expected SHA-256")):
        alternate = args.copy()
        alternate[index] = value
        refused = subprocess.run(alternate, capture_output=True, timeout=15)
        if refused.returncode != 1 or refused.stdout or expected not in refused.stderr:
            raise ValueError("RDMA report accepted a different port or digest")
    print(f"Selected passive RDMA port evidence correlates: {result['status']} (no fabric traffic)")


def smoke_selected_hdmi(binary, directory, cap, connector):
    evidence = Path(directory) / "not-created-by-hdmi-plan.json"
    preview = bringup_preview(cap, secrets.token_hex(16), str(evidence), hdmi_connector=connector)
    step, = [row for row in preview["steps"] if row["id"] == "selected_hdmi_connector"]
    if (preview["execution"] != "none" or evidence.exists() or step["status"] != "planned"
            or step["argv"] != ["eld-engine", "hdmi", "connector", "--connector", connector]):
        raise ValueError("HDMI check is unsupported or differs from the selected plan")
    raw = invoke(binary, *step["argv"][1:])
    if not 0 < len(raw) <= step["max_stdout_bytes"]:
        raise ValueError("HDMI report exceeded the planned output size")
    report = Path(directory) / "selected-hdmi-connector.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_hdmi_connector.py"
    argv = [sys.executable, "-B", str(checker), "--report", str(report), "--connector",
            connector, "--expected-sha256", digest]
    receipt = parse(invoke(*argv))
    if (receipt["connector"] != connector or receipt["report_sha256"] != digest
            or receipt["active_timing"] != "not_assessed" or receipt["device_sampled"] is not False):
        raise ValueError("unexpected HDMI receipt scope")
    other = "card0-HDMI-A-1" if connector != "card0-HDMI-A-1" else "card0-HDMI-A-2"
    for index, value, expected in (
            (-3, other, b"differs from selected HDMI connector"),
            (-1, ("0" if digest[0] != "0" else "1") + digest[1:], b"differs from expected SHA-256")):
        alternate = argv.copy()
        alternate[index] = value
        bad = subprocess.run(alternate, timeout=15, capture_output=True)
        if bad.returncode != 1 or bad.stdout or expected not in bad.stderr:
            raise ValueError("HDMI report accepted inconsistent selection")
    print(f"Selected passive HDMI connector evidence correlates: {receipt['status']} (timing not measured)")


def smoke_selected_cooling(binary, directory, cap, device):
    evidence = Path(directory) / "not-created-by-cooling-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(evidence), cooling_device=device)
    step, = [row for row in plan["steps"] if row["id"] == "selected_thermal_cooling_state"]
    if (plan["execution"] != "none" or evidence.exists() or step["status"] != "planned"
            or step["argv"] != ["eld-engine", "thermal", "cooling", "--device", device]):
        raise ValueError("cooling check is unsupported or differs from the selected plan")
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("cooling report exceeded the planned output size")
    report = Path(directory) / "selected-thermal-cooling.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_thermal_cooling_evidence.py"
    command = [sys.executable, "-B", str(checker), "--report", str(report), "--device",
               device, "--expected-sha256", digest]
    result = parse(invoke(*command))
    if (result["device"] != device or result["digest_selection"] != "matched"
            or result["cooling_health"] != "not_assessed" or result["throttling"] != "not_assessed"):
        raise ValueError("unexpected cooling report scope")
    bad = command.copy()
    bad[-3] = "cooling_device1" if device == "cooling_device0" else "cooling_device0"
    rejected = subprocess.run(bad, capture_output=True, timeout=15)
    if rejected.returncode != 1 or rejected.stdout or b"wrong cooling report schema or device" not in rejected.stderr:
        raise ValueError("cooling report accepted a different selected device")
    print(f"Selected passive ordinal cooling evidence correlates: {result['status']} (physical cooling not measured)")


def smoke_selected_sata(binary, directory, cap, link):
    evidence = Path(directory) / "not-created-by-sata-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(evidence), sata_link=link)
    step, = [row for row in plan["steps"] if row["id"] == "selected_sata_link"]
    if (plan["execution"] != "none" or evidence.exists() or step["status"] != "planned"
            or step["argv"] != ["eld-engine", "storage", "sata-link", "--link", link]):
        raise ValueError("SATA check is unsupported or differs from the selected plan")
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("SATA report exceeded the planned output size")
    report = Path(directory) / "selected-sata-link.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_sata_link_evidence.py"
    command = [sys.executable, "-B", str(checker), "--report", str(report), "--link",
               link, "--expected-sha256", digest]
    result = parse(invoke(*command))
    if (result["link"] != link or result["report_sha256"] != digest
            or result["throughput_measured"] is not False
            or result["drive_health"] != "not_assessed"):
        raise ValueError("unexpected SATA report scope")
    alternate = "link2" if link == "link1" else "link1"
    bad = command.copy()
    bad[-3] = alternate
    rejected = subprocess.run(bad, capture_output=True, timeout=15)
    if rejected.returncode != 1 or rejected.stdout or b"wrong SATA report scope or link" not in rejected.stderr:
        raise ValueError("SATA report accepted a different selected link")
    print(f"Selected passive SATA link evidence correlates: {result['status']} (throughput not measured)")


def smoke_selected_block_stats(binary, directory, cap, device):
    evidence = Path(directory) / "not-created-by-block-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(evidence), block_device=device)
    step, = [row for row in plan["steps"] if row["id"] == "selected_block_io_counters"]
    if (plan["execution"] != "none" or evidence.exists() or step["status"] != "planned"
            or step["argv"] != ["eld-engine", "storage", "block-stats", "--device", device]):
        raise ValueError("block stats check is unsupported or differs from the selected plan")
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("block stats report exceeded the output size")
    report = Path(directory) / "selected-block-stats.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_block_stats_evidence.py"
    command = [sys.executable, "-B", str(checker), "--report", str(report), "--device",
               device, "--expected-sha256", digest]
    result = parse(invoke(*command))
    if (result["device"] != device or result["report_sha256"] != digest
            or result["throughput_measured"] is not False or result["hardware_identity"] != "not_verified"):
        raise ValueError("unexpected block stats report scope")
    bad = command.copy()
    bad[-3] = "sdb" if device == "sda" else "sda"
    refused = subprocess.run(bad, capture_output=True, timeout=15)
    if refused.returncode != 1 or refused.stdout or b"wrong block stats scope or device" not in refused.stderr:
        raise ValueError("block stats report accepted for a different device")
    print(f"Selected passive block stats evidence correlates: {result['status']} (throughput not measured)")


def smoke_selected_block_queue(binary, directory, cap, device):
    evidence = Path(directory) / "not-created-by-block-queue-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(evidence), block_queue_device=device)
    step, = [row for row in plan["steps"] if row["id"] == "selected_block_queue_profile"]
    if (plan["execution"] != "none" or evidence.exists() or step["status"] != "planned"
            or step["argv"] != ["eld-engine", "storage", "block-queue", "--device", device]):
        raise ValueError("block queue check is unsupported or differs from the selected plan")
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("block queue report exceeded the output size")
    report = Path(directory) / "selected-block-queue.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_block_queue_evidence.py"
    command = [sys.executable, "-B", str(checker), "--report", str(report), "--device",
               device, "--expected-sha256", digest]
    result = parse(invoke(*command))
    if (result["device"] != device or result["report_sha256"] != digest
            or result["media_type"] != "not_assessed" or result["throughput"] != "not_assessed"
            or result["hardware_identity"] != "not_verified"):
        raise ValueError("unexpected block queue report scope")
    for idx, value, error in (
        (-3, "sdb" if device == "sda" else "sda", b"wrong block queue report scope or device"),
        (-1, ("1" if digest.startswith("0") else "0") + digest[1:], b"report differs from selected SHA-256"),
    ):
        bad = command.copy()
        bad[idx] = value
        refused = subprocess.run(bad, capture_output=True, timeout=15)
        if refused.returncode != 1 or refused.stdout or error not in refused.stderr:
            raise ValueError("block queue report accepted against a mismatched selection or digest")
    print(f"Selected passive block queue evidence correlates: {result['status']} (media and throughput unassessed)")


def smoke_selected_pcie_locality(binary, directory, cap, device):
    evidence = Path(directory) / "not-created-by-locality-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(evidence), pcie_locality_device=device)
    step, = [row for row in plan["steps"] if row["id"] == "selected_pcie_locality"]
    argv = ["eld-engine", "pcie", "locality", "--device", device]
    if plan["execution"] != "none" or evidence.exists() or step.get("argv") != argv:
        raise ValueError("locality command differs from selected preview")
    raw = invoke(binary, *argv[1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("locality report exceeded the output limit")
    report = Path(directory) / "selected-pcie-locality.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_pcie_locality_evidence.py"
    command = [sys.executable, "-B", str(checker), "--report", str(report), "--device",
               device, "--expected-sha256", digest]
    receipt = parse(invoke(*command))
    doc = parse(raw)
    fields = {k: doc[k] for k in ("numa_node", "local_cpu_ids") if k in doc}
    if (receipt["status"] != doc["status"] or receipt["report_sha256"] != digest
            or receipt["fields"] != fields or receipt["digest_selection"] != "matched"
            or receipt["affinity"] != "not_assessed" or receipt["device_sampled"] is not False):
        raise ValueError("locality observation and offline receipt differ")
    wrong = command.copy()
    wrong[-3] = "0000:00:00.1" if device == "0000:00:00.0" else "0000:00:00.0"
    refused = subprocess.run(wrong, capture_output=True, timeout=15)
    if refused.returncode != 1 or refused.stdout or b"differently selected" not in refused.stderr:
        raise ValueError("locality report accepted a different function")
    print(f"Selected passive PCIe locality correlates: {receipt['status']} (affinity unassessed)")


def smoke_selected_kernel_module(binary, directory, cap, module):
    evidence = Path(directory) / "not-created-by-module-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(evidence), kernel_module=module)
    step, = [row for row in plan["steps"] if row["id"] == "selected_kernel_module_labels"]
    argv = ["eld-engine", "kernel", "module", "--name", module]
    if plan["execution"] != "none" or evidence.exists() or step.get("argv") != argv:
        raise ValueError("kernel module command differs from the selected preview")
    raw = invoke(binary, *argv[1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("kernel module report exceeded the output limit")
    report = Path(directory) / "selected-module-labels.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_kernel_module_evidence.py"
    command = [sys.executable, "-B", str(checker), "--report", str(report), "--module",
               module, "--expected-sha256", digest]
    receipt = parse(invoke(*command))
    doc = parse(raw)
    labels = {k: doc[k] for k in ("version", "source_checksum") if k in doc}
    if (receipt["status"] != doc["status"] or receipt["report_sha256"] != digest
            or receipt["fields"] != labels or receipt["device_sampled"] is not False
            or receipt["module_binary_identity"] != "not_verified"
            or receipt["device_firmware"] != "not_assessed"):
        raise ValueError("module label observation and offline receipt differ")
    wrong = command.copy()
    wrong[-3] = "xhci_hcd" if module == "xhci_pci" else "xhci_pci"
    refused = subprocess.run(wrong, capture_output=True, timeout=15)
    if refused.returncode != 1 or refused.stdout or b"different module" not in refused.stderr:
        raise ValueError("module receipt accepted a different selector")
    print(f"Selected passive module labels correlate: {receipt['status']} (binary identity unverified)")


def smoke_selected_hugetlb(binary, directory, cap, size_kib):
    evidence = Path(directory) / "not-created-by-hugetlb-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(evidence), hugetlb_size_kib=size_kib)
    step, = [row for row in plan["steps"] if row["id"] == "selected_hugetlb_pool"]
    expected = ["eld-engine", "memory", "hugepages", "--size-kib", str(size_kib)]
    if (plan["execution"] != "none" or evidence.exists() or step.get("argv") != expected
            or step.get("counter_unit") != "pages" or step.get("allocation") != "not_assessed"):
        raise ValueError("HugeTLB command differs from the selected read-only preview")
    raw = invoke(binary, *expected[1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("HugeTLB report exceeded the output limit")
    report = Path(directory) / "selected-hugetlb.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_hugetlb_evidence.py"
    command = [sys.executable, "-B", str(checker), "--report", str(report), "--size-kib",
               str(size_kib), "--expected-sha256", digest]
    receipt = parse(invoke(*command))
    doc = parse(raw)
    if (receipt["status"] != doc["status"] or receipt["report_sha256"] != digest
            or receipt["digest_selection"] != "matched" or receipt["counters"] != doc.get("counters", {})
            or receipt["device_sampled"] is not False or receipt["allocation"] != "not_assessed"):
        raise ValueError("HugeTLB observation and offline receipt differ")
    wrong = command.copy()
    wrong[-3] = "1024" if size_kib == 2048 else "2048"
    refused = subprocess.run(wrong, capture_output=True, timeout=15)
    if refused.returncode != 1 or refused.stdout or b"differently selected" not in refused.stderr:
        raise ValueError("HugeTLB report accepted for a different pool")
    print(f"Selected passive HugeTLB evidence correlates: {receipt['status']} (allocation unassessed)")


def smoke_selected_hwmon_input(binary, directory, cap, sensor, channel, kind):
    if kind not in ("fan", "power", "temperature"):
        raise ValueError("unsupported hwmon input smoke")
    expected_state = {"fan": ("rpm", "cooling_health"), "power": ("raw_value", "power_health"),
                      "temperature": ("raw_value", "thermal_health")}
    value_key, health_key = expected_state[kind]
    proposed = Path(directory) / f"not-created-by-{kind}-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(proposed),
                           **{f"{kind}_sensor": sensor, f"{kind}_channel": channel})
    step, = [row for row in plan["steps"] if row["id"] == f"selected_hwmon_{kind}"]
    expected = ["eld-engine", "hwmon", kind, "--sensor", sensor, "--channel", str(channel)]
    if plan["execution"] != "none" or proposed.exists() or step.get("argv") != expected or step.get(health_key) != "not_assessed":
        raise ValueError("hwmon command differs from the selected read-only preview")
    raw = invoke(binary, *expected[1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("hwmon report exceeded the output limit")
    doc = parse(raw)
    report = Path(directory) / f"selected-hwmon-{kind}.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / f"check_hwmon_{kind}_evidence.py"
    command = [sys.executable, "-B", str(checker), "--report", str(report), "--sensor", sensor,
               "--channel", str(channel), "--expected-sha256", digest]
    receipt = parse(invoke(*command))
    if (receipt["status"] != doc["status"] or receipt["report_sha256"] != digest
            or receipt[value_key] != doc.get("raw_value")
            or receipt["device_sampled"] is not False or receipt["hardware_identity"] != "not_verified"
            or (kind == "fan" and receipt["digest_selection"] != "matched")
            or (kind == "power" and receipt["unit"] != "microwatt")
            or (kind == "temperature" and (receipt["unit"] != "unknown"
                or receipt["input_schema_version"] != 2 or step.get("unit") != "unknown"))):
        raise ValueError("hwmon observation and offline receipt differ")
    wrong = command.copy()
    wrong[-3] = "2" if channel == 1 else "1"
    refused = subprocess.run(wrong, capture_output=True, timeout=15)
    if refused.returncode != 1 or refused.stdout or b"does not match the selected" not in refused.stderr:
        raise ValueError("hwmon report accepted after the requested channel changed")
    print(f"Selected passive {kind} evidence correlates: {receipt['status']} (health unassessed)")


def smoke_selected_voltage(binary, directory, cap, sensor, channel):
    evidence = Path(directory) / "not-created-by-voltage-plan.json"
    plan = bringup_preview(cap, secrets.token_hex(16), str(evidence),
                           voltage_sensor=sensor, voltage_channel=channel)
    step, = [row for row in plan["steps"] if row["id"] == "selected_hwmon_voltage"]
    if (plan["execution"] != "none" or evidence.exists() or step["status"] != "planned"
            or step["argv"] != ["eld-engine", "hwmon", "voltage", "--sensor", sensor,
                                "--channel", str(channel)]):
        raise ValueError("voltage check is unsupported or differs from the selected plan")
    raw = invoke(binary, *step["argv"][1:])
    if len(raw) > step["max_stdout_bytes"]:
        raise ValueError("voltage report exceeded the planned output size")
    report = Path(directory) / "selected-hwmon-voltage.json"
    report.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    checker = Path(__file__).resolve().parents[1] / "scripts" / "check_hwmon_voltage_evidence.py"
    command = [sys.executable, "-B", str(checker), "--report", str(report), "--sensor", sensor,
               "--channel", str(channel), "--expected-sha256", digest]
    result = parse(invoke(*command))
    if (result["sensor"] != sensor or result["channel"] != channel
            or result["report_sha256"] != digest or result["unit"] != "millivolt"
            or result["rail_health"] != "not_assessed"):
        raise ValueError("unexpected voltage report scope")
    bad = command.copy()
    bad[-3] = "1" if channel == 0 else "0"
    rejected = subprocess.run(bad, capture_output=True, timeout=15)
    if rejected.returncode != 1 or rejected.stdout or b"differs from selected sensor or channel" not in rejected.stderr:
        raise ValueError("voltage report accepted a different channel")
    print(f"Selected passive hwmon voltage evidence correlates: {result['status']} (rail health not assessed)")


def smoke(binary, pcie_health_device=None, cpufreq_policy=None, usb_device=None, cooling_device=None, sata_link=None, block_device=None,
          voltage_sensor=None, voltage_channel=None, block_queue_device=None, fan_sensor=None, fan_channel=None,
          power_sensor=None, power_channel=None, temperature_sensor=None, temperature_channel=None, hugetlb_size_kib=None, kernel_module=None, pcie_locality_device=None, hdmi_connector=None,
          rdma_device=None, rdma_port=None):
    with tempfile.TemporaryDirectory(prefix="eld-hub-passive-") as directory:
        cap = parse(invoke(binary, "capabilities"))
        version = invoke(binary, "--version")
        if version != f"eld-engine {cap['package_version']}\n".encode():
            raise ValueError("human version output disagrees with compiled capabilities")
        invalid = subprocess.run([str(binary), "--version", "--help"],
                                 capture_output=True, timeout=15)
        if invalid.returncode != 1 or invalid.stdout:
            raise ValueError("version must reject extra arguments without stdout")
        if cap["contracts"].get("passive_kernel_clocksource") != {
                "schema": 1, "scope": "clocksource0_sysfs", "sample_relation": "separate_reads"}:
            raise ValueError("unexpected kernel clocksource capability")
        clocksource = parse(invoke(binary, "kernel", "clocksource"))
        if (clocksource.get("kind") != "kernel_clocksource"
                or clocksource.get("scope") != "clocksource0_sysfs"
                or clocksource.get("sample_relation") != "separate_reads"
                or clocksource.get("active_label_comparison") not in ("same_label", "different_labels", "not_assessed")):
            raise ValueError("unexpected kernel clocksource observation")
        if cap["contracts"].get("passive_board_firmware") != {
                "schema": 1, "scope": "dmi_bios_metadata", "sample_relation": "separate_reads"}:
            raise ValueError("unexpected board firmware capability")
        firmware = parse(invoke(binary, "board", "firmware"))
        fields = firmware.pop("fields")
        if firmware != {"schema_version": 1, "kind": "board_firmware",
                        "scope": "dmi_bios_metadata", "sample_relation": "separate_reads"}:
            raise ValueError("unexpected board firmware scope")
        if type(fields) is not dict or fields.keys() != {"vendor", "version", "date_label"}:
            raise ValueError("unexpected board firmware fields")
        for field in fields.values():
            if type(field) is not dict:
                raise ValueError("unexpected board firmware value")
            status = field.get("status")
            if status == "observed":
                value = field.get("value")
                if (field.keys() != {"status", "value"} or type(value) is not str
                        or not 0 < len(value.encode("utf-8")) <= 256):
                    raise ValueError("invalid observed DMI label")
            elif status not in ("invalid", "unavailable", "inaccessible") or field.keys() != {"status"}:
                raise ValueError("invalid withheld DMI label")
        if cap["contracts"].get("passive_boot_uptime") != {
                "schema": 1, "scope": "procfs_uptime", "unit": "centiseconds"}:
            raise ValueError("boot uptime capability differs from the capture")
        boot = invoke(binary, "boot", "uptime")
        boot_check = verify_boot_uptime(boot, hashlib.sha256(boot).hexdigest())
        if boot_check["digest_selection"] != "matched" or boot_check["device_sampled"]:
            raise ValueError("unexpected offline boot uptime verification")
        if cap["contracts"].get("passive_memory_capacity") != {"schema": 1, "scope": "procfs_meminfo"}:
            raise ValueError("memory capacity contract differs from the capture")
        memory = invoke(binary, "memory", "capacity")
        evidence = verify_memory_capacity(memory, hashlib.sha256(memory).hexdigest())
        if evidence["digest_selection"] != "matched" or evidence["device_sampled"]:
            raise ValueError("unexpected offline memory capacity verification")
        smoke_baseline_capture(binary, directory)
        smoke_vmstat_capture(binary, directory, cap)
        smoke_vmstat_window(binary, directory, cap)
        smoke_irq_affinity(binary, directory, cap)
        smoke_irq_counts(binary, directory, cap)
        smoke_network_queue_steering(binary, directory, cap)
        smoke_pcie_irqs(binary, directory, cap)
        smoke_pcie_iommu(binary, directory, cap)
        smoke_offline_amdgpu(binary, directory)
        # Standalone outputs must meet the same producer schema as nested
        # system-health data. Separate reads can change; do not compare values.
        verify_numa_inventory(parse(invoke(binary, "numa", "inventory")))
        verify_pressure_snapshot(parse(invoke(binary, "pressure")))
        absent_edac = "mc9999999"
        edac_path = Path("/sys/devices/system/edac/mc") / absent_edac
        if edac_path.exists() or edac_path.is_symlink():
            raise ValueError("test EDAC controller unexpectedly exists")
        local = Path(directory)
        cap_file = local / "edac-window-capabilities.json"
        cap_raw = invoke(binary, "capabilities")
        cap_file.write_bytes(cap_raw)
        planner = Path(__file__).resolve().parents[1] / "scripts" / "plan_board_bringup.py"
        inactive = local / "not-created-by-edac-preview.json"
        plan_raw = invoke(sys.executable, "-B", str(planner), "--capabilities", str(cap_file),
                          "--capabilities-sha256", hashlib.sha256(cap_raw).hexdigest(),
                          "--evidence-path", str(inactive), "--run-id", secrets.token_hex(16),
                          "--edac-window-controller", absent_edac, "--edac-window-ms", "25")
        edac_plan = parse(plan_raw)
        edac_step, = [s for s in edac_plan["steps"] if s["id"] == "selected_edac_window"]
        if (inactive.exists() or edac_plan["execution"] != "none" or edac_step != {
                "id": "selected_edac_window", "status": "planned", "scope": "standalone_readonly",
                "max_stdout_bytes": 4096, "requested_wait_ms": 25, "memory_health": "not_assessed",
                "workload_execution": "none",
                "argv": ["eld-engine", "ram", "edac", "--controller", absent_edac, "--sample-ms", "25"]}):
            raise ValueError("EDAC preview differs from the selected read-only window")
        report_file = local / "edac-window.json"
        raw_window = invoke(binary, *edac_step["argv"][1:])
        if len(raw_window) > edac_step["max_stdout_bytes"]:
            raise ValueError("EDAC window exceeded planned stdout bound")
        report_file.write_bytes(raw_window)
        edac_checker = Path(__file__).resolve().parents[1] / "scripts" / "check_edac_window.py"
        window_receipt = parse(invoke(sys.executable, "-B", str(edac_checker),
                                      "--report", str(report_file), "--controller", absent_edac,
                                      "--expected-sha256", hashlib.sha256(raw_window).hexdigest()))
        if (window_receipt["hardware_authenticity"] != "not_verified"
                or window_receipt["result"]["delta"] != {
                    "status": "not_comparable", "reason": "controller_observation_unavailable"}):
            raise ValueError("an absent EDAC controller must not produce counter deltas")
        profiles = (
            ([], None, None),
            (["system-health", "timeline"], None, None),
            # With no dependence on what is actually installed in the runner.
            (["timeline"], "0000:00:00.0=0000:0000", None),
            (["timeline"], None, absent_edac),
        )
        for i, (options, required_pcie, edac_controller) in enumerate(profiles):
            token = secrets.token_hex(16)
            output = Path(directory) / f"evidence-{i}.json"
            preview = plan(cap, token, str(output), options, required_pcie, edac_controller)
            if any(row["status"] != "planned" for row in preview["optional"]):
                raise ValueError("local build did not advertise expected passive options")
            # Use only the deterministic argv from the local capability planner.
            stdout = invoke(binary, *preview["argv"])
            result = verify(read_bounded(output), stdout, token, preview)
            actual = parse(stdout)
            if edac_controller is None and "edac_health" in actual:
                raise ValueError("unexpected EDAC section by default")
            if edac_controller is not None:
                edac = actual.get("edac_health", {})
                expected = {"schema_version": 1, "kind": "linux_edac_memory",
                            "controller": edac_controller, "source": "linux_sysfs",
                            "result": {"status": "unavailable"}}
                if edac != expected:
                    raise ValueError("missing EDAC controller was not explicitly unavailable")
                standalone = invoke(binary, "ram", "edac", "--controller", absent_edac)
                if parse(standalone) != expected:
                    raise ValueError("standalone and qualification EDAC observations differ")
                capture = Path(directory) / "edac-standalone.json"
                capture.write_bytes(standalone)
                digest = hashlib.sha256(standalone).hexdigest()
                checker = Path(__file__).resolve().parents[1] / "scripts" / "check_edac_health_evidence.py"
                receipt = parse(invoke(sys.executable, "-B", str(checker), "--report", str(capture),
                                       "--controller", absent_edac, "--expected-sha256", digest))
                if (receipt["digest_selection"], receipt["result"], receipt["memory_health"]) != (
                        "matched", {"status": "unavailable"}, "not_assessed"):
                    raise ValueError("standalone EDAC checker altered the unavailable state")
                preview["argv"][preview["argv"].index("--edac-controller") + 1] = "mc0"
                try:
                    verify(read_bounded(output), stdout, token, preview)
                except ValueError as exc:
                    if "EDAC controller differs from plan" not in str(exc):
                        raise
                else:
                    raise ValueError("EDAC evidence matched the wrong controller")

            if result["status"] != "correlated" or result["hardware_authenticity"] != "not_verified":
                raise ValueError("unexpected offline validation result")
        smoke_missing(lambda *args: invoke(binary, *args), directory, cap)
        card = "mmc9999999:abcd"
        card_sysfs = Path("/sys/bus/mmc/devices") / card
        if card_sysfs.exists() or card_sysfs.is_symlink():
            raise ValueError("test card unexpectedly exists")
        if cap["contracts"]["passive_mmc_health"]["scope"] != "cached_sysfs_only":
            raise ValueError("wrong optional MMC capability")
        token = secrets.token_hex(16)
        output = Path(directory) / "evidence-mmc.json"
        planned = plan(cap, token, str(output), ["timeline"], mmc_card=card)
        stdout = invoke(binary, *planned["argv"])
        observation = parse(stdout)
        if observation["mmc_health"] != {"schema_version": 1, "card": card, "status": "unavailable"}:
            raise ValueError("absent MMC was not reported as unavailable")
        smoke_standalone_mmc(binary, directory, card, observation["mmc_health"])
        phases = [phase["phase"] for phase in observation["observation_timeline"]["phases"]]
        if phases != ["mmc_health", "inventory"]:
            raise ValueError("unexpected MMC observation phase order")
        saved = read_bounded(output)
        if verify(saved, stdout, token, planned)["status"] != "correlated":
            raise ValueError("MMC report did not correlate")
        other = deepcopy(planned)
        other["argv"][other["argv"].index("--mmc-card") + 1] = "mmc9999998:abcd"
        try:
            verify(saved, stdout, token, other)
        except ValueError as exc:
            if "selected card mismatch" not in str(exc):
                raise
        else:
            raise ValueError("MMC report was accepted for the wrong card")
        token = secrets.token_hex(16)
        thermal_output = Path(directory) / "planned-thermal.json"
        thermal = plan(cap, token, str(thermal_output), [], thermal_sample_ms=5)
        thermal_stdout = invoke(binary, *thermal["argv"])
        thermal_saved = read_bounded(thermal_output)
        if verify(thermal_saved, thermal_stdout, token, thermal)["status"] != "correlated":
            raise ValueError("planned thermal evidence did not correlate")
        changed_window = deepcopy(thermal)
        changed_window["argv"][-1] = "6"
        try:
            verify(thermal_saved, thermal_stdout, token, changed_window)
        except ValueError as exc:
            if "thermal window differs" not in str(exc):
                raise
        else:
            raise ValueError("planned thermal evidence accepted a different duration")
        token = secrets.token_hex(16)
        output = Path(directory) / "evidence-windows.json"
        planned = plan(cap, token, str(output), ["system-health", "timeline"],
                       network_interface="lo", network_sample_ms=5, thermal_sample_ms=5,
                       pressure_samples=2, pressure_gap_ms=100)
        stdout = invoke(binary, *planned["argv"])
        observation = parse(stdout)
        required = (
            observation["network_health"]["requested_wait_ms"],
            observation["inventory"]["thermal_window"]["requested_wait_ms"],
            observation["system_health"]["pressure_series"]["sample_count"],
        )
        if required != (5, 5, 2) or not observation["observation_timeline"]["phases"]:
            raise ValueError("passive sample windows were missing or did not match the invocation")
        saved = read_bounded(output)
        receipt = verify(saved, stdout, token, planned)
        other = deepcopy(planned)
        other["argv"][other["argv"].index("--pressure-series-gap-ms") + 1] = "101"
        try:
            verify(saved, stdout, token, other)
        except ValueError as exc:
            if "pressure series differs from trusted plan" not in str(exc):
                raise
        else:
            raise ValueError("pressure evidence matched a different trusted plan")
        if receipt["status"] != "correlated" or receipt["hardware_authenticity"] != "not_verified":
            raise ValueError("unexpected window validation result")
        if pcie_health_device is not None:
            smoke_selected_pcie(binary, directory, cap, pcie_health_device)
        if cpufreq_policy is not None:
            smoke_selected_cpufreq(binary, directory, cap, cpufreq_policy)
        if usb_device is not None:
            smoke_selected_usb(binary, directory, cap, usb_device)
        if rdma_device is not None or rdma_port is not None:
            smoke_selected_rdma(binary, directory, cap, rdma_device, rdma_port)
        if hdmi_connector is not None:
            smoke_selected_hdmi(binary, directory, cap, hdmi_connector)
        if cooling_device is not None:
            smoke_selected_cooling(binary, directory, cap, cooling_device)
        if sata_link is not None:
            smoke_selected_sata(binary, directory, cap, sata_link)
        if block_device is not None:
            smoke_selected_block_stats(binary, directory, cap, block_device)
        if block_queue_device is not None:
            smoke_selected_block_queue(binary, directory, cap, block_queue_device)
        if fan_sensor is not None:
            smoke_selected_hwmon_input(binary, directory, cap, fan_sensor, fan_channel, "fan")
        if power_sensor is not None:
            smoke_selected_hwmon_input(binary, directory, cap, power_sensor, power_channel, "power")
        if pcie_locality_device is not None:
            smoke_selected_pcie_locality(binary, directory, cap, pcie_locality_device)
        if kernel_module is not None:
            smoke_selected_kernel_module(binary, directory, cap, kernel_module)
        if hugetlb_size_kib is not None:
            smoke_selected_hugetlb(binary, directory, cap, hugetlb_size_kib)
        if temperature_sensor is not None:
            smoke_selected_hwmon_input(binary, directory, cap, temperature_sensor, temperature_channel, "temperature")
        if voltage_sensor is not None:
            smoke_selected_voltage(binary, directory, cap, voltage_sensor, voltage_channel)
    print("Engine passive evidence smoke passed (baseline, negotiated options, PCIe/EDAC plan, missing NIC/NVMe, and read windows)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=Path, help="trusted locally built Engine executable")
    parser.add_argument("--pcie-health-device", help="opt in to one known local BDF; no auto-pick")
    parser.add_argument("--cpufreq-policy", help="opt in to one known local policy; no auto-pick")
    parser.add_argument("--usb-link-device", help="opt in to one known local USB topology device")
    parser.add_argument("--rdma-device", help="opt in to one known local RDMA device")
    parser.add_argument("--rdma-port", type=int, help="explicit port of --rdma-device")
    parser.add_argument("--hdmi-connector", help="opt in to one known HDMI connector; no auto-pick")
    parser.add_argument("--thermal-cooling-device", help="opt in to one known cooling-device state")
    parser.add_argument("--sata-link", help="opt in to one known SATA topology link")
    parser.add_argument("--block-queue-device", help="opt in to one known block-device queue profile")
    parser.add_argument("--block-stats-device", help="opt in to one known block-device counter snapshot")
    parser.add_argument("--pcie-locality-device", help="opt in to locality for one known PCI function")
    parser.add_argument("--kernel-module", help="opt in to one explicitly selected kernel-module label set")
    parser.add_argument("--hugetlb-size-kib", type=int, help="opt in to one explicitly selected HugeTLB pool")
    parser.add_argument("--temperature-sensor", help="opt in to one known raw hwmon temperature input")
    parser.add_argument("--temperature-channel", type=int)
    parser.add_argument("--power-sensor", help="opt in to one known hwmon instantaneous power input")
    parser.add_argument("--power-channel", type=int)
    parser.add_argument("--fan-sensor", help="opt in to one known hwmon fan sensor")
    parser.add_argument("--fan-channel", type=int)
    parser.add_argument("--voltage-sensor", help="opt in to one known hwmon voltage sensor")
    parser.add_argument("--voltage-channel", type=int)
    parsed = parser.parse_args()
    if (parsed.rdma_device is None) != (parsed.rdma_port is None):
        parser.error("--rdma-device and --rdma-port must be used together")
    if (parsed.voltage_sensor is None) != (parsed.voltage_channel is None):
        parser.error("--voltage-sensor and --voltage-channel must be used together")
    if (parsed.fan_sensor is None) != (parsed.fan_channel is None):
        parser.error("--fan-sensor and --fan-channel must be used together")
    if (parsed.power_sensor is None) != (parsed.power_channel is None):
        parser.error("--power-sensor and --power-channel must be used together")
    if (parsed.temperature_sensor is None) != (parsed.temperature_channel is None):
        parser.error("--temperature-sensor and --temperature-channel must be used together")
    smoke(parsed.engine.resolve(strict=True),
          parsed.pcie_health_device, parsed.cpufreq_policy, parsed.usb_link_device,
          parsed.thermal_cooling_device, parsed.sata_link, parsed.block_stats_device,
          parsed.voltage_sensor, parsed.voltage_channel, parsed.block_queue_device,
          parsed.fan_sensor, parsed.fan_channel, parsed.power_sensor, parsed.power_channel,
          parsed.temperature_sensor, parsed.temperature_channel, parsed.hugetlb_size_kib, parsed.kernel_module,
          parsed.pcie_locality_device, parsed.hdmi_connector, parsed.rdma_device, parsed.rdma_port)
