"""Verify explicit passive checks don't turn absent selectors into zero readings."""
import argparse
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
print(f"{len(candidates)} explicit absent selectors passed without inventing observed data.")
