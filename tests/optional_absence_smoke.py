"""Verify explicit passive checks don't turn absent selectors into zero readings."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("engine", type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parent
candidates = [
    (["--kernel-module", "eld_ci_fixture_missing"], Path("/sys/module/eld_ci_fixture_missing"),
     "module labels correlate"),
    (["--pcie-locality-device", "ffff:ff:1f.7"], Path("/sys/bus/pci/devices/ffff:ff:1f.7"),
     "PCIe locality correlates"),
    (["--hugetlb-size-kib", "1073741824"], Path("/sys/kernel/mm/hugepages/hugepages-1073741824kB"),
     "HugeTLB evidence correlates"),
    (["--hdmi-connector", "card9999999-HDMI-A-9999999"], Path("/sys/class/drm/card9999999-HDMI-A-9999999"),
     "HDMI connector evidence correlates"),
    (["--rdma-device", "eld_ci_fixture_missing", "--rdma-port", "1"],
     Path("/sys/class/infiniband/eld_ci_fixture_missing"), "RDMA port evidence correlates"),
]
cmd = [sys.executable, "-B", str(root / "hub_passive_smoke.py"), str(args.engine.resolve(strict=True))]
for selection, path, _ in candidates:
    if path.exists() or path.is_symlink():
        parser.error(f"explicitly absent fixture unexpectedly exists: {selection[0]}")
    cmd.extend(selection)
result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
if result.returncode:
    raise SystemExit("Optional passive absence smoke failed.")
output = result.stdout.decode("utf-8")
for _, _, label in candidates:
    if output.count(f"Selected passive {label}: unavailable ") != 1:
        raise SystemExit(f"Missing exact unavailable result for {label}.")
policy = "policy9999999"
policy_path = Path("/sys/devices/system/cpu/cpufreq") / policy
if policy_path.exists() or policy_path.is_symlink():
    parser.error("explicitly absent CPUFreq stats fixture unexpectedly exists")
engine = str(args.engine.resolve(strict=True))
stats = subprocess.run([engine, "cpufreq", "stats", "--policy", policy],
                       capture_output=True, check=True, timeout=5)
if json.loads(stats.stdout) != {"schema_version": 1, "kind": "cpufreq_stats",
                                "policy": policy, "status": "unavailable"} or stats.stderr:
    raise SystemExit("CPUFreq stats did not preserve unavailable.")
missing_disk = "eld_ci_fixture_missing"
device = Path("/sys/block") / missing_disk
if device.exists() or device.is_symlink():
    parser.error("explicitly absent block transfer fixture unexpectedly exists")
transfer = subprocess.run([engine, "storage", "block-transfer-limits", "--device", missing_disk],
                          capture_output=True, check=True, timeout=5)
if json.loads(transfer.stdout) != {
        "schema_version": 1, "kind": "linux_block_transfer_limits",
        "scope": "kernel_queue_transfer_limits_only", "device": missing_disk,
        "sample_relation": "separate_reads", "device_opened": False,
        "throughput_measured": False, "state_change": "none",
        "result": {"status": "unavailable"}} or transfer.stderr:
    raise SystemExit("Block transfer limits did not preserve unavailable.")
invalid = subprocess.run([engine, "storage", "block-transfer-limits", "--device", "../loop0"],
                         capture_output=True, timeout=5)
if invalid.returncode == 0 or invalid.stdout:
    raise SystemExit("Invalid explicit whole-disk selector was accepted.")
policy = subprocess.run([engine, "storage", "block-queue-policy", "--device", missing_disk],
                        capture_output=True, check=True, timeout=5)
if json.loads(policy.stdout) != {
        "schema_version": 1, "kind": "linux_block_queue_policy",
        "scope": "kernel_queue_policy_labels_only", "device": missing_disk,
        "sample_relation": "separate_reads", "device_opened": False,
        "state_change": "none", "result": {"status": "unavailable"}} or policy.stderr:
    raise SystemExit("Block queue policy did not preserve unavailable.")
invalid = subprocess.run([engine, "storage", "block-queue-policy", "--device", "../loop0"],
                         capture_output=True, timeout=5)
if invalid.returncode == 0 or invalid.stdout:
    raise SystemExit("Invalid whole-disk queue selector was accepted.")
print(f"{len(candidates) + 3} explicit absent selectors passed without inventing observed data.")
