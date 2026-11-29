"""Short dedicated CI fixture for actual multi-workload stress receipts."""
import argparse
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_stress_outcome import verify  # noqa: E402


def smoke(binary, run_id, folder):
    summary_file = folder / "summary.json"
    events_file = folder / "events.ndjson"
    workload_set = ("cpu", "ram", "network")
    p = subprocess.run([str(binary), "stress", "auto", "--duration", "2s",
                        "--duration-ms", "100", "--buffer-kib", "64", "--network-mib", "1",
                        "--run-id", run_id, "--summary-json", str(summary_file),
                        "--events-ndjson", str(events_file)],
                       cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=10)
    if p.returncode != 0:
        raise SystemExit("Short local-loopback stress subprocess did not exit successfully")
    summary, events = summary_file.read_bytes(), events_file.read_bytes()
    args = (summary, events, hashlib.sha256(summary).hexdigest(), hashlib.sha256(events).hexdigest(),
            p.returncode, run_id)
    reply = verify(*args, expected_duration_secs=2, expected_workloads=workload_set)
    if (reply["status"] != "completed" or reply["stop_reason"] != "duration_limit"
            or reply["duration_evidence"] != "reached" or reply["rounds_completed"] < 1
            or reply["workload_set_binding"] != "matched" or reply["run_id_binding"] != "matched"):
        raise SystemExit("Short workload receipt failed the independently selected run contract")
    metrics = json.loads(summary)["workload_metrics"]
    if any(int(metrics[k]["count"]) <= 0 for k in workload_set):
        raise SystemExit("Short receipt lacks positive work in a selected workload")
    try:
        verify(*args, expected_duration_secs=2, expected_workloads=("cpu", "ram"))
    except ValueError as exc:
        if "summary workload set differs" not in str(exc):
            raise
    else:
        raise SystemExit("The checker accepted a missing selected workload")
    print("Two-second CPU, RAM and loopback receipt verified; no physical soak claim.")


def storage_budget_smoke(binary, folder):
    scratch = folder / "scratch"
    scratch.mkdir(mode=0o700)
    summary_file, events_file = folder / "summary.json", folder / "events.ndjson"
    run_id = secrets.token_hex(16)
    p = subprocess.run([str(binary), "stress", "auto", "--test", "storage", "--duration", "5s",
                        "--storage-dir", str(scratch), "--storage-mib", "1",
                        "--run-id", run_id, "--summary-json", str(summary_file),
                        "--events-ndjson", str(events_file)], cwd=folder, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    if p.returncode != 0:
        raise SystemExit("Bounded scratch-file stress did not exit successfully")
    summary, events = summary_file.read_bytes(), events_file.read_bytes()
    checked = verify(summary, events, hashlib.sha256(summary).hexdigest(),
                     hashlib.sha256(events).hexdigest(), p.returncode, run_id,
                     expected_duration_secs=5, expected_workloads=("storage",))
    payload = json.loads(summary)
    if (checked["status"] != "completed" or checked["stop_reason"] != "storage_budget"
            or checked["duration_evidence"] != "not_reached"
            or payload["storage_bytes_written"] != "1048576"
            or payload["workload_metrics"]["storage"]["count"] != "1048576"
            or any(scratch.iterdir())):
        raise SystemExit("Storage budget completion did not prove exact byte counts and scratch cleanup")
    print("One-MiB scratch-file budget verified; elapsed soak was not reached.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("engine", type=Path)
    a = p.parse_args()
    binary = a.engine.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="eld-stress-contract-") as tmp:
        smoke(binary, secrets.token_hex(16), Path(tmp))
    with tempfile.TemporaryDirectory(prefix="eld-storage-contract-") as tmp:
        storage_budget_smoke(binary, Path(tmp))
