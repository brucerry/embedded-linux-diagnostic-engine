# Passive diagnostic input for Hub

The Engine runs on the Linux device. Hub owns orchestration, retention and
correlation. This contract does not imply Hub GUI support or a deployment grant.

1. Run the digest-verified binary with `capabilities`. Only select optional
   system health if `contracts.passive_system_health.schema` is 1.
2. Choose a fresh, private directory for the run. Invoke the approved fixed
   argument list, for example
   `eld-engine qualify passive --include-system-health --run-id HEX32 --evidence-json NEW_PATH`.
   Substitute a fresh nonzero 32-character lowercase hexadecimal token and a new
   path. Use an explicit profile, NIC or NVMe selection only when approved.
3. Require the exact invocation to exit successfully before retrieving the
   new file. Enforce the advertised 1 MiB file limit and the schema versions.
   Match the token, report type and observation to the command output. Store a
   hash of the original file, an authenticated device/session association, and
   the controller receipt time independently of the device's wall clock.
   Keep retrieved files in a controller-owned directory. The reference reader
   rejects final-component symlinks and detectable file replacement during
   its read; this does not authenticate the device or secure an untrusted
   directory.
4. Keep metric states as reported. Unavailable, invalid, inaccessible and an
   observed zero convey different information. NUMA memory sizes and pressure
   totals are decimal strings and must not round through floating point.
   Repeated snapshots can support trends but are not a prediction or verdict.

The optional `qualification.system_health` object contains read-only NUMA
topology and kernel pressure snapshots. Qualification schema v1 without the flag
is unchanged. No load, active accelerator operation, driver modification,
reflash or remediation is performed. Treat unknown contracts as unsupported.

## Saved NIC driver information

`contracts.offline_network_driver_info.schema=1` selects a local offline
decoder, not a remote NIC query. Supply one independently acquired 196-byte
little-endian `ETHTOOL_GDRVINFO` sample on stdin. Save the decoder stdout
(up to 4 KiB), independently record the original capture digest, and check
both without touching a live device:

```sh
python3 -B scripts/check_network_driver_capture.py --capture driver-info.bin \
    --report driver-info.json --expected-sha256 "$RECORDED_CAPTURE_SHA256"
```

The verifier compares fields against the selected bytes. It cannot verify
origin, device, firmware state, or health. Keep raw bytes private and bind
the capture to its source separately.

## Selected interface driver binding

When `contracts.passive_network_driver_binding` advertises schema 1 and
scope `explicit_interface_only`, use an operator-approved interface and a
literal argument list such as `["network", "driver", "--interface", "eth0"]`.
Require a successful exit and cap captured stdout at 4 KiB. Record the selected
interface, authenticated target and stdout digest independently of the report.

```sh
python3 -B scripts/check_network_driver_binding.py --report binding.json \
    --interface eth0 --expected-sha256 "$RECORDED_STDOUT_SHA256"
```

An observed device may be unbound; a bound driver may not expose a module.
Neither a missing value nor a successful check establishes firmware version,
throughput, NIC health, or the authenticated target identity. This contract does
not run or require a live ethtool capture.

## Selected interface PCI mapping

When `contracts.passive_network_pci_device` advertises schema 1 and
`explicit_interface_only`, pass an approved interface via literal arguments
`["network", "pci-device", "--interface", "eth0"]`. Require successful exit,
cap stdout at 4 KiB and bind it to the separately authenticated target.

```sh
python3 -B scripts/check_network_pci_device.py --report nic-pci.json \
    --interface eth0 --expected-sha256 "$RECORDED_STDOUT_SHA256"
```

Only an `observed` result can select a PCI address for a separately approved
check against the same target. Unavailable PCIe link attributes are not a
failure of the mapping, and the offline check does not establish continuity.

## Selected interface queue topology

When `contracts.passive_network_queue_topology.schema=1` is advertised, choose
one approved interface and use a literal argument list such as
`["network", "queues", "--interface", "eth0"]`. Require a successful exit
and cap stdout at 16 KiB. Record the interface, digest and authenticated
target separately from the output. Use the offline verifier to check both
the selected interface and the saved bytes without reading device state:

```sh
python3 -B scripts/check_network_queue_evidence.py --report queues.json \
    --interface eth0 --expected-sha256 "$RECORDED_STDOUT_SHA256"
```

Queue IDs are kernel observations. They do not establish physical queue
capacity or throughput. A changed or withheld report is not a zero count.

### Group saved queue and PCI observations

On the controller, provide separate digests for both saved reports and one
independently selected interface:

```sh
python3 -B scripts/summarize_network_topology.py --interface eth0 \
    --queues queues.json --queue-sha256 "$QUEUES_SHA256" \
    --pci-device nic-pci.json --pci-sha256 "$NIC_PCI_SHA256"
```

Add `--binding driver.json --binding-sha256 "$DRIVER_SHA256"` to include a
separately captured `eld-engine network driver --interface eth0` report.
The checker refuses a different interface or digest and emits no partial
summary. When the optional report is not supplied, the driver field is absent;
an accepted report with `no_backing_device` is a distinct observation.

This is a label-based summary for display, not proof that the captures came
from the same device, boot, or instant. Keep authenticated target and capture
timing outside this summary. It preserves each report's status and does not
infer link health, firmware, throughput, or physical queue capacity.

## Selected local RDMA port

The bring-up preview accepts `--rdma-device mlx5_0 --rdma-port 1` when the
deployed Engine advertises `contracts.passive_rdma_port` schema 1 and
`explicit_local_port_only`. The preview checks neither availability nor
hardware identity and does not run a command. If separately approved, run
the literal command, require successful exit, cap stdout at 4 KiB, and check
the captured bytes and selected port on the controller:

```sh
python3 -B scripts/check_passive_rdma_report.py --report rdma.json \
    --device mlx5_0 --port 1 --expected-sha256 "$RDMA_SHA256"
```

This is the kernel's local port view, not a throughput or Ethernet rate
measurement. See the [local port guide](network.md#passive-local-rdma-port).

For two separately saved inputs, create an offline comparison receipt:

```sh
python3 -B scripts/import_rdma_comparison_evidence.py \
  --report rdma.json --report-sha256 "$RDMA_SHA256" \
  --capture attrs.json --capture-sha256 "$CAPTURE_SHA256" \
  --device mlx5_0 --port 1
```

The versioned receipt binds the two byte digests and the explicit report port.
It shows `match`, `different` or `not_comparable` with per-attribute statuses.
It does not copy the raw attribute strings, authenticate either input, establish
the capture's port, probe a device, or measure throughput. Treat this as a future
Hub import contract, not as a currently available Hub UI feature.
The [synthetic test catalog](../tests/fixtures/rdma-import/catalog.json) pins
sample inputs and exact receipts for all three outcomes. Paths in the catalog
are relative to `tests/fixtures/`. This is test data, not a hardware result.

## Selected logical I2C adapter

Use `--voltage-sensor hwmon0 --voltage-channel 0` to preview a separately
selected read-only voltage observation. The saved capabilities must advertise
`passive_hwmon_voltage` schema 1, scope `explicit_sensor_channel_only`, and
unit `millivolt`. The preview never dispatches the command and does not
identify a rail or judge power health. See [voltage evidence](power.md#read-one-hwmon-voltage-channel).

The preview accepts `--block-stats-device nvme0n1` only for an explicitly
selected kernel name and a captured `passive_block_io_counters` schema 1
capability with scope `block_layer_counters_only`. It emits the separate
read-only command `eld-engine storage block-stats --device nvme0n1`
without running it. A saved digest verifies the selected report, not drive
identity or continuity across captures. This is one snapshot, not measured
throughput. See [block I/O counters](storage.md#passive-block-io-counters).

The bring-up preview accepts `--sata-link link1` for one explicitly selected
libata link when the captured Engine advertises `passive_sata_link_speed`
schema 1 and scope `libata_sysfs_attributes_only`. The standalone command
is `eld-engine storage sata-link --link link1`; the preview does not run it.
Validate saved output with the [SATA evidence checker](storage.md#passive-sata-link-speed).
Negotiated speed is not throughput or drive health.

The bring-up preview accepts `--thermal-cooling-device cooling_device0` for
one explicitly selected device when the Engine advertises
`passive_thermal_cooling_state` schema 1 and scope
`explicit_cooling_device_only`. The read-only standalone command is
`eld-engine thermal cooling --device cooling_device0`; nothing is dispatched
by the preview. Use `scripts/check_thermal_cooling_evidence.py` for a saved
result. The ordinal state is not RPM, airflow or proof of cooling performance.

The bring-up preview accepts `--usb-link-device 1-3.2` only for an explicitly
selected, canonical non-root USB device and the Engine's
`passive_usb_device_link` schema 1 capability with scope
`kernel_reported_speed_only`. It previews a separate, read-only
`eld-engine usb link --device 1-3.2` command with a 4096-byte stdout budget.
There is no automatic selection or dispatch, and the snapshot is not a
throughput measurement. Use `scripts/check_usb_link_evidence.py` to check a
saved result against the selected device and SHA-256.

The bring-up preview accepts `--i2c-adapter-bus 0` only as an explicitly
requested, standalone metadata check when the Engine advertises
`passive_i2c_adapter_label` schema 1 and `logical_adapter_metadata_only`.
It does not run a command, probe the bus, or determine device identity.
For a separately approved capture, require successful exit, cap stdout at
4 KiB and [verify the saved label](peripherals.md#read-one-i2c-adapter-label)
using the selected bus and independently recorded digest.

## Global transparent hugepage settings

The bring-up preview lists `eld-engine memory thp-policy` only on an explicit
`--thp-policy` request and when `passive_thp_policy` advertises schema 1 and
`global_sysfs_settings_only`. It does not execute the command. For separately
authorized capture, require successful exit, cap stdout at 4 KiB, and verify
the saved file against its source digest with the
[THP checker](system.md#read-the-global-thp-policy). Do not infer allocation or
per-process behavior from these settings.

## Selected CPU thermal throttle snapshot

When `contracts.passive_cpu_thermal_throttle` advertises schema 1 and
`explicit_logical_cpu_only`, use an operator-selected logical CPU, for
example `["thermal", "throttle", "--cpu", "0"]`. Require successful command
exit and cap stdout at 4 KiB. Record its digest on the source and pass that
digest to the controller check:

```sh
python3 -B scripts/check_cpu_throttle_evidence.py --report throttle.json --cpu 0 \
    --expected-sha256 "$THROTTLE_SHA256"
```

An unbound check can help review a file, but it is not an exact evidence match.
The board bring-up preview accepts `--throttle-cpu 0` to list this as a
separate check. It does not execute it or add it to the baseline.

Keep unavailable distinct from zero. Show core and package counts separately;
these are cumulative events, not current throttling. Do not sum package
counts across logical CPUs, compare numbers across boots, or infer thermal
health. Authenticate the target separately. See the [CPU throttle guide](system.md#read-cpu-thermal-throttle-events).

## Selected kernel module labels

Select this stdout-only command when the deployed Engine advertises
`contracts.passive_kernel_module_labels.schema=1` and the operator selects a
module previously observed in a driver binding. Invoke a literal argument
list, for example `["kernel", "module", "--name", "xhci_pci"]`. Require successful
command exit, cap captured stdout at 4 KiB and select its digest independently.
Keep the authenticated target association outside the JSON.

```sh
python3 -B scripts/check_kernel_module_evidence.py --report module.json \
    --module xhci_pci --expected-sha256 "$RECORDED_STDOUT_SHA256"
```

The verifier checks the selected module, digest and schema without reading
sysfs. Missing metadata is not a driver fault. A version or source checksum
is not the device firmware version or a digest of the running binary.

## Active stress handoff (separate from passive diagnostics)

Stress requires an explicit operator selection of the target, workload and
duration. Do not start it as a fallback for unavailable passive evidence. Use
the deployed binary's `capabilities` result, not its release name:

- Require `contracts.stress_evidence_run_id.schema=1` for controller-bound
  evidence. Generate a fresh nonzero lowercase hex32 ID and give the Engine two
  new output paths in a private target directory. Retain the selected ID and
  command arguments independently.
- Expose cooperative cancellation only with
  `contracts.stress_cooperative_stop.schema=1` and a controller-owned stdin
  pipe for the Engine process. Ask for cancellation by closing its writer.
  Closing the entire SSH session is not proof of cancellation. The Engine
  checks the pipe between rounds; a blocked kernel I/O call can still delay
  exit. Do not report cancellation while waiting for the result.
- Record the normal remote command exit separately. Retrieve both files before
  removing the target directory, with a 16 KiB summary limit and 1 MiB NDJSON
  limit, and record their digests (the stream permits at most 4,034 lines).
  Use [the offline stress verifier](stress.md#optional-final-json-summary)
  with those two digests, the observed exit, and the selected run ID.
  Separate a verified nonzero cancellation from a verified workload failure.
  If transport was lost, exit was not observed, or evidence is incomplete,
  report an unconfirmed outcome; do not replay the stress run automatically.

A normal duration-limited exit can include one shortened round. Do not count
that round as complete. A matching run ID and exit code are not proof of
workload correctness or device identity; keep the authenticated session
association separately. This is an Engine-side handoff for future Hub
integration, not current Hub GUI support.

## Offline HugeTLB pool review

HugeTLB is a separate stdout command, not part of the passive qualification
envelope. Select it only if the deployed Engine advertises
`contracts.passive_hugetlb_pool.schema=1` and the operator selects a valid pool size.
A future Hub implementation should construct the literal argument list
`["memory", "hugepages", "--size-kib", "2048"]` for a selected 2048 KiB pool,
not accept shell or sysfs paths from the report. Require successful exit and
cap stdout at 8 KiB before retaining it. Record trusted command arguments,
binary digest, device/session association, and exit status separately from the
JSON.

To review the saved stdout against independently selected size and digest:

```sh
python3 -B scripts/check_hugetlb_evidence.py --report hugetlb.json \
    --size-kib 2048 --expected-sha256 "$RECORDED_STDOUT_SHA256"
```

Keep the raw file. The projection separates pool and counter status and
preserves exact counts as strings in pages. Do not label total as persistent,
derive available memory, or mark an unavailable pool as a passing zero count.
A matching digest establishes byte equality, not target identity or
successful collection. This example is an Engine-side offline contract,
not an existing Hub GUI feature.

## Accelerator error counters

Do not use the AMDGPU RAS sysfs error-count files as passive telemetry.
Some kernel/ASIC combinations reset hardware error counters as a side effect
of the read. A read-only file descriptor does not prevent this. This Engine
contract does not open those files or advertise live RAS support. Lab imports
of previously captured observations are a separate, offline operation.

[Linux 6.6 AMDGPU read path](https://github.com/torvalds/linux/blob/v6.6/drivers/gpu/drm/amd/amdgpu/amdgpu_ras.c#L600-L622)

When `contracts.offline_amdgpu_ras.schema` is 1, Hub can decode previously
captured AMDGPU RAS text locally via the fixed argument list
`accelerator amdgpu-ras-decode --capture-text TEXT`. Provide the capture
text as a literal argument (128 ASCII bytes maximum), not a path or shell
fragment. Never read live sysfs RAS attributes to supply this command.
`decoded` is a parsing status; it says nothing about the device or when the
text was collected. Keep provenance outside this output, do not treat it as a
live metric, and never calculate a hardware-counter delta from this alone.

To validate a saved decode without accessing the GPU:

```sh
python3 -B scripts/check_amdgpu_ras_evidence.py --report ras.json
```

Use `--expected-sha256` only with an independently trusted file digest.
A matching file preserves the exact counts or reports unavailable with no
counts. The format contains no PCI address, so the checker cannot attribute
the result to a GPU or establish counter continuity.

An Engine advertising `contracts.passive_pcie_health.schema=1` accepts the
optional `--pcie-health-device BDF` argument. A second opt-in,
`--pcie-health-sample-ms` (1–2000), takes two reads without applying load.
The evidence preserves actual monotonic interval and separates endpoint
observations, upstream observations, and root-hierarchy totals. Do not
sum those scopes, attribute a partner's errors to the endpoint, or compare
windows across a boot/device change. A missing requested BDF is a command
error; use the board profile checks if the expectation is that a device
must exist. This does not measure PCIe throughput.

For trusted plan verification, give the planner one explicit
`--pcie-health-device BDF`. It selects a single snapshot by default;
`--pcie-health-sample-ms MS` opts into an advertised bounded window. The
verifier checks the target, requested and measured intervals, observer
scopes, and reported per-device and root AER arithmetic. It cannot
independently authenticate boot or sysfs identity or judge link performance.
The bring-up preview supports either mode. It does not silently fall
back to a single snapshot when a requested interval is unsupported. A
planned marker does not imply device presence or physical verification.

On an authorized Linux test host with an explicitly identified PCIe device,
add `--pcie-health-device BDF` to `tests/hub_passive_smoke.py` to exercise
a passive window and a changed-plan refusal. The smoke does not select a
PCIe device on its own or apply throughput load.

Pass `--plan` to the verifier with the trusted plan previously generated
by `scripts/plan_hub_passive.py` for this run. The verifier checks run ID,
evidence size, and the exact planned set of optional observations; a skipped
feature is not counted as present. This reference mode covers only the
planner's supported passive invocations. The CLI receipt adds `plan_sha256` only
when it verifies a plan, binding the exact supplied bytes for audit comparison.
The digest is not a signature. This mode does not run the plan, verify the
remote output path, or authenticate the plan or device.

For local contract testing, `scripts/check_hub_evidence.py` correlates
already retrieved, bounded stdout and evidence files with a supplied run ID.
It does not establish trusted transfer, device identity, or command exit
status. Those are required separately in Hub. Keep the original evidence.
An AER category-set change can be a previously omitted kernel category
becoming nonzero; preserve both snapshots and the not-comparable reason.
Never substitute zero or assign the new error to the endpoint from that
interval alone.

When `contracts.passive_pcie_expectation.schema` is 1, a caller can specify
`--require-pcie BDF=VVVV:DDDD` instead of `--board-profile`. Read
`inventory.required_pcie` for each expectation's result. A `mismatch`
means the actual IDs differ from the supplied IDs; it is not proof of a
hardware fault. For a demonstration, use a deliberately wrong expectation
on a known present device without changing the device. The observation is
reported with a successful command exit; Hub must inspect the row status.

The offline verifier checks unique device addresses and consistency between
the state and reported expected/observed IDs. A matching pair does not prove
that the capture came from that device. For an explicit check, pass the same
canonical BDF list to `plan_hub_passive.py --require-pcie BDF[=vvvv:dddd][,...]`.
The preview refuses absent capability; with `--plan` the verifier also matches
each expected BDF and ID pair in order. Other board profiles remain outside
this reference plan.

### Summarize independent saved runs

For a small offline interoperability demo, `scripts/summarize_hub_evidence.py`
groups up to eight previously retrieved, correlated report pairs by
caller-selected host labels. It does not discover devices or authenticate
those labels. It counts named PCIe expectation states per host only. The
same BDF on two hosts is not the same device. A report with no expectation
rows is not a pass. Keep each original report and its digest; do not use a
demo summary to trigger remediation.

On a controller where both stdout and evidence were retrieved separately:

```sh
python3 -B scripts/summarize_hub_evidence.py \
    --run target-a "$RUN_A" a.evidence.json a.stdout.json \
    --run target-b "$RUN_B" b.evidence.json b.stdout.json
```

Use a distinct run ID for each invocation. Keep the labels and run IDs in the
controller's records, not inferred from the report filenames. A swapped
stdout or reused run ID is rejected rather than silently attributed to
another target. The summary's `source_identity` remains `not_verified`.

The `pressure_series` capability supports a short passive comparison window.
Use `--include-system-health --pressure-series-samples N --pressure-series-gap-ms MS`
to include it in run-bound evidence. Both values are required: 2–8 samples,
100–1000 ms between reads. Each sample records its start and end relative to
that process's series start. Observations are not synchronized across resources,
hosts or runs. No workload or permanent collector is started. Do not interpret
a missing PSI metric as zero or compare the monotonic offsets across devices.

The offline verifier also checks that optional series metadata, sample count,
sequence and monotonic intervals agree with the evidence envelope. Matching
stdout alone cannot make malformed timing valid; these checks still do not
authenticate the host or attest that a process exited successfully.

To report two passive observations of one named interface, use
`--network-interface NAME --network-health-sample-ms MS` (1–2000 ms).
The existing single observation remains the default. Reported deltas require
matching interface and boot identity and usable counters; missing identity or
counter resets do not mean zero change. This option does not generate traffic
or measure throughput.

For this read window, the offline verifier requires the same named interface
in both snapshots and a measured interval within the enclosing run. When the
reported continuity permits comparison, it recomputes each comparable
unsigned 64-bit counter difference, including exact values above the
JavaScript safe-integer limit. Missing counters remain unavailable, and a
decrease produces a possible-reset result instead of a negative delta.
The verifier checks consistency, not the authenticity of the link identity.

A saved single snapshot from the released Engine is valid input too. It does
not imply a measured interval or delta. Its counter fields are checked as
canonical decimal strings and unavailable observations must not contain an
invented value. If `--plan` calls for a two-sample window, a single snapshot
does not satisfy it.

To inspect already collected evidence offline:

```sh
python3 scripts/check_hub_evidence.py --evidence saved.json --stdout stdout.json --run-id HEX32
```

For exact-byte checking, add both `--expected-evidence-sha256` and
`--expected-stdout-sha256` with lowercase digests recorded independently
when selecting the files. Both saved files must match, even if a change
would not alter their parsed JSON. Without these options the checker
correlates content and reports the actual evidence digest; neither mode
authenticates the originating device.

Replace `HEX32` with the trusted run ID, not a value inferred from the files.
`stdout.json` must be the independently saved stdout from that same run.
The checker does not run diagnostics, and a correlated result does not
authenticate the device or attest its health.

To include two passive Linux thermal observations in run-bound evidence,
select `--thermal-sample-ms MS` (1–2000 ms). The inventory's `thermal_window`
reports the measured interval and matches differences by observed sensor
identity. Missing, changed, or unsupported sensors do not imply zero change.
No heating load is started, and the window is not synchronized with NIC or
pressure observations.

Display temperatures and differences as **kernel-reported thermal zone
values**, not verified physical sensor readings. With thermal emulation
enabled, Linux can return an emulated value through the usual `temp`
attribute, and the generic `emul_temp` control is write-only. The Engine
does not change emulation or establish which source produced a value.
A correlated report or a valid difference is not sensor attestation.
See the [Linux temperature getter](https://github.com/torvalds/linux/blob/v6.12/drivers/thermal/thermal_helpers.c#L88-L115)
and [sysfs interface](https://github.com/torvalds/linux/blob/v6.12/drivers/thermal/thermal_sysfs.c#L234-L260).

The passive planner accepts `--thermal-sample-ms MS` only when the selected
Engine advertises the requested duration. For archived evidence, the
verifier's `--plan` check binds that exact request; a different or missing
interval is refused even when the saved output and stdout agree.
The bring-up preview's same option records planned, unsupported or not
requested without executing a run. A planned thermal row explicitly labels
the values as kernel-reported and physical sensor provenance as unverified.

Where the Linux powercap driver exposes them, per-zone `power_microwatts`
and `max_power_range_microwatts` are decimal strings, distinct from the
energy counter and range. Some drivers expose only energy. An unavailable or
inaccessible power attribute is not zero. Do not sum parent and child zones,
interpret ranges as measurements, or treat one zone as whole-device power.
The offline verifier validates both released energy-only rows and newer
power-capable rows. It rejects numbers encoded as JSON numeric values,
out-of-range counters, duplicate zones and values attached to unavailable
fields. A valid observation is not a power or energy attestation.

`inventory.cpu_thermal_throttle` retains separate core and package-counter
observations per logical CPU. The same physical package counter can be
reported at several CPUs; do not sum those rows into a machine-wide count.
The verifier checks decimal counters, unique ordered CPU observers and
withheld states. This is not proof of a throttling interval or its cause.

CPU frequency evidence keeps the scaling driver's reported frequency
separate from any current hardware frequency exposed by the kernel.
The verifier requires distinct ordered policy rows and positive observed
kHz values. An unavailable hardware reading is not filled in from a
scaling estimate or a policy limit.

The reference verifier checks the requested interval, inventory baseline,
ordered zone set and signed difference arithmetic. It preserves
`not_comparable` because device identity is not exported in the report.
It does not authenticate the sensor or convert correlation into a hardware
qualification.

Use `--include-timeline` to correlate the passive phases within a single
qualification invocation. The optional `observation_timeline` includes only
invoked phases in their actual sequential order, with start and finish offsets
measured in milliseconds from one process-local monotonic clock. Equal offsets
are possible for sub-millisecond reads. A phase's presence does not establish
device availability or synchronize measurements across hosts.

The v1 verifier checks that the phase list matches the report sections actually
present. It rejects missing, duplicated, unexpected, overlapping or misordered
phases and offsets beyond the enclosing evidence duration. A missing timeline
remains valid for previous reports or runs that did not request the option.

## Offline command preview

`scripts/plan_hub_passive.py` turns a bounded, previously captured capability
report into a fixed argument array. It refuses missing required v1 contracts
and marks unadvertised optional `system-health` or `timeline` as unsupported;
it never executes a command. A preview does not authenticate the captured
report or establish that the nominated report directory is fresh and private.
The controller must verify those independently and confirm device/run/exit
identity before accepting evidence. Pass `--capabilities-sha256` to either
offline planner to require the exact saved capture selected by the caller.
A mismatch refuses the preview without output and a match leaves the plan
schema unchanged. The expected digest must come from the caller's verified
selection; hashing an untrusted capture alone does not authenticate it.

The selected EDAC option takes only a passive snapshot and is accepted
only when an Engine advertises `passive_edac_health`. New independent
contracts advertise saved PCIe snapshots, explicit peer receipts, and
single-line offline Jetson decoding. They describe software support only.
They do not imply a device exists, authorize workload execution, or make
raw continuity identifiers suitable for logging or upload.


### Preview a combined passive report

This example previews loopback, selected memory and storage controllers,
thermal samples, Linux pressure, and a phase timeline. Set the inputs from
an independently verified capability capture, a caller-generated 32-character
lowercase hexadecimal run ID, and a fresh absolute evidence path. Replace
the controller and interface examples with exact selections for the target.

```sh
python3 -B scripts/plan_hub_passive.py \
  --capabilities "$CAPTURE" --capabilities-sha256 "$CAPTURE_SHA256" \
  --run-id "$RUN_ID" --evidence-path "$EVIDENCE_PATH" \
  --network-interface lo --network-sample-ms 100 \
  --edac-controller mc0 --nvme-controller nvme0 \
  --thermal-sample-ms 120 --feature system-health --feature timeline \
  --pressure-series-samples 2 --pressure-series-gap-ms 120 > "$PLAN"
```

This only writes the local plan. It does not run or authorize diagnostics.
Review `optional` for features the selected binary does not advertise.
If an explicitly selected option cannot be planned, the planner fails
rather than silently replacing it. After a separately authorized run,
verify the saved evidence and independently captured stdout together:

```sh
python3 -B scripts/check_hub_evidence.py \
  --evidence "$EVIDENCE_PATH" --stdout "$STDOUT_PATH" \
  --run-id "$RUN_ID" --plan "$PLAN"
```

An unavailable controller is not a zero-error reading. Loopback is not a
physical NIC test, samples run sequentially, and a correlated report does
not qualify the device.

## Offline Jetson GPU capture handoff

Only offer the decoder when the selected Engine advertises
`contracts.offline_tegrastats.schema=1`. Give
`["accelerator", "tegrastats-decode", "--rail", "VDD_GPU_SOC"]`
only when the operator chose that exact rail. If no rail was selected, omit
both rail arguments. Pass one saved bounded ASCII sample on stdin, not a
command or path. This decoder does not start tegrastats or contact a board;
any future live collector needs separate authorization and validation.

Keep the original sample, its digest, the independent device association
if known, and the Engine binary digest. Retain the decoded stdout and its
digest separately. Use `scripts/check_tegrastats_evidence.py` with the same
explicit rail (when present) and the recorded stdout digest. Rail labels
are part of the result, not a proof of GPU-only power. A valid decode does
not attest the source, correlate clocks or qualify GPU hardware.

## Fixture-backed NVIDIA capture format

`accelerator nvidia-health-decode --device BDF --capture-text TEXT` is an
offline decoder, not a GPU probe. Its adapter record is one bounded ASCII
line: `eld_nvml_v1,BDF,TEMP_C,POWER_MW,CORRECTED_VOLATILE_TOTAL,UNCORRECTED_VOLATILE_TOTAL`.
Each metric is an unsigned decimal or one of `unsupported`, `unavailable`
and `inaccessible`. Example synthetic record (not a GPU observation):
`eld_nvml_v1,00000000:65:00.0,45,40000,0,unsupported`.
Use the separately selected Linux PCI address `0000:65:00.0` for this example.
The decoder preserves counter precision and refuses mismatched addresses, but
cannot authenticate the device, collector or time. It does not accept a path,
run a vendor tool, attach to a workload, or read live NVML. The power value's
sampling behavior depends on the collecting hardware and vendor API.

Render `ecc_scope: volatile_total` as a single-capture counter, not an
interval or lifetime count. A Linux driver reload can reset it in the same
boot. This format carries no driver-load identity, so do not derive a delta
from it alone, even if the later total is higher. See
[optional NVIDIA health capture](gpu.md#optional-nvidia-health-capture).

[NVIDIA NVML device queries](https://docs.nvidia.com/deploy/nvml-api/latest/api/group__nvmlDeviceQueries.html)

### Passive board bring-up preview

Use `scripts/plan_board_bringup.py --help` for a capability-based bring-up
preview. It groups the normal inventory, supported system-health and timeline
checks, and explicitly requested PCIe/EDAC observations into one passive
plan. A device check that was not requested remains distinct from an
unsupported software feature. The preview excludes CPU/RAM load, writes,
peer traffic, and hardware fixture actions. It does not check installed
hardware, launch commands, or authenticate the source capability capture.

An explicit `--cpufreq-policy policy0` adds a separate read-only command
preview if the saved capabilities advertise the matching policy contract.
The command is not appended to `qualify passive` and the preview does not
check whether the policy exists on the board. Save that command's output
separately and check it with
[`check_cpufreq_policy_evidence.py`](system.md#read-one-cpu-frequency-policy).
The reading does not establish thermal throttling.

Use `--kernel-taint` to preview a separate read of the running kernel's
diagnostic bitmask if the capability is advertised. This is not part of
`qualify passive`; it neither reads kernel logs nor concludes root cause.
Verify saved bytes separately using the [kernel taint checker](system.md#read-the-running-kernel-taint-flags).

For a review of multiple explicit, standalone checks, use a saved capabilities
snapshot from the exact intended Engine binary and a digest selected independently:

```sh
python3 -B scripts/plan_board_bringup.py \
  --capabilities capabilities.json --capabilities-sha256 "$CAPABILITIES_SHA256" \
  --run-id 0123456789abcdef0123456789abcdef --evidence-path /tmp/qualification.json \
  --kernel-module xhci_pci --pcie-locality-device 0000:01:00.0 \
  --pcie-sriov-device 0000:01:00.0 --pcie-runtime-pm-device 0000:01:00.0 \
  --hugetlb-size-kib 2048 --block-queue-device nvme0n1
```

These arguments are examples, not hardware defaults. Each selected command
is a separate `standalone_readonly` step with its own output bound. A
`planned` row means the saved capability contract matched; it does not mean
the device exists. The preview does not create the evidence file or execute
a command. Hub should present the exact standalone command before execution
and preserve its report and digest separately from `qualify passive`. Use the
component guides for [kernel module and HugeTLB evidence](system.md), [PCIe
locality](pcie.md#selected-pcie-function-locality),
[SR-IOV counts](pcie.md#inspect-sr-iov-counts-on-a-selected-pci-function),
[PCI runtime power management](pcie.md#inspect-pci-runtime-power-management),
and [block queue geometry](storage.md#passive-block-queue-profile). Runtime
PM previews do not change device state or measure energy. To preview a runtime-PM counter window, select both
`--pcie-runtime-pm-window-device 0000:01:00.0` and `--pcie-runtime-pm-window-ms 250`.
A planned row still does not run the window; it reports bounded argv for
explicit review. Use the [separate saved-window checker](pcie.md#inspect-pci-runtime-power-management)
on the resulting bytes.

### Offline comparison across selected boards

Run `python3 scripts/summarize_board_pcie.py --manifest /private/batch/batch.json`
on the controller. The v1 manifest is an object with `schema_version: 1` and a
`boards` array of 1–16 records. Each record has an operator-chosen `board` label,
`run_id`, observed `process_exit`, and `sha256` with separate `evidence`, `stdout`,
and `plan` digests. Save the three raw files alongside the manifest as
`<run_id>.evidence.json`, `<run_id>.stdout.json`, and `<run_id>.plan.json`.

Supply a trusted manifest and private input directory. The script recomputes the
digests and rechecks each raw evidence pair against its plan. It refuses repeated
board labels, run IDs, and evidence digests within the batch. Each explicit PCIe
requirement result stays on its own board; an invalid entry rejects the whole
batch. This checks local consistency, not remote identity, a trusted timestamp,
or replay across batches. It does not compute manufacturing yield or qualify
any board.

For new batches use `schema_version: 2`. Every manifest row additionally has
`expected_engine_sha256` from the asset chosen by the controller and two additional
digests under `sha256`: `profile` and `capture`. In the same private directory save:

- `<run_id>.profile.json`: `schema_version: 1`, a `profile_id` label, and
  `require_pcie` in the same syntax as the CLI flag. The requirements must
  match the run plan, including expected vendor/device IDs when specified.
- `<run_id>.capture.json`: `schema_version: 1`, `board`, `run_id`, `process_exit`,
  and `engine_sha256` measured and recorded by the trusted controller. The
  measured digest must match the expected asset, and the rest must match the
  selected run.

Verify the artifact and launch identity on the controller before making a
capture record. The offline summary checks consistency of that record, not
bytes on the target, runtime attestation, or hardware identity. Existing v1
batches have no binary or profile binding.

The `comparison.groups` list groups board labels only if both their exact
profile bytes and Engine asset digest match. The profile label is for humans;
two revisions can have the same label. Use a byte-for-byte copy of the approved
profile for intended peers rather than reserializing the JSON. The report lists
v1 boards under `comparison.unbound_boards` instead of grouping them. A group
does not combine outcomes, prove comparable hardware, or measure yield.

For a bounded coverage check, keep an independently selected approval roster
of expected board labels, exact profile SHA-256 and Engine SHA-256. Use
`scripts/check_board_batch_coverage.py --manifest CAPTURES --roster ROSTER
--expected-roster-sha256 SHA256`. The v1 roster has a `boards` array whose
rows contain `board`, `profile_sha256`, and `engine_sha256`. The v2 capture
manifest may contain no rows if none have arrived yet. Counts distinguish
`no_capture`, unavailable, not assessed, and the explicit PCIe requirement
pass/fail outcomes. A capture for an unlisted board or with the wrong exact
profile or Engine digest is refused. These counts describe only the selected
evidence, not production yield or release approval. For reproducible handoffs,
also add `--expected-manifest-sha256 SHA256` using an independently recorded
capture-manifest digest. This rejects a different snapshot, even if it
describes the same board labels. A digest does not establish freshness or
authenticity on its own.

To preview a passive NIC window, specify both `--network-interface eth0` and
`--network-sample-ms 1000` to `plan_hub_passive.py`. The selected capture must
advertise the window and its interval bound. The generated plan never runs
anything and does not assume a default interface. When this plan is supplied
to the evidence verifier, the interface and interval must match both saved
snapshots and the window as appropriate; the verifier checks counter
arithmetic separately.

`plan_hub_passive.py --nvme-controller nvme0` previews a single explicitly
selected controller only when the capture advertises the sysfs-only contract.
The evidence verifier requires the same controller and `smart_sampled: false`.
A withheld controller stays withheld; this check performs no raw I/O and
cannot infer SMART status or drive health.

## Offline NVMe SMART comparison

Use two already-captured 512-byte SMART pages, the corresponding saved
Engine decodes, and trusted digests. This command never acquires a page:

```sh
python3 scripts/compare_nvme_smart_evidence.py \
  --before before.bin before.json BEFORE_SHA256 \
  --after after.bin after.json AFTER_SHA256
```

Supply independently identified captures from the same controller and
the same SMART log scope (controller-wide or the same namespace), in the
correct order. The checker verifies each page and decode, refuses two
byte-identical pages as insufficient evidence of distinct captures, and
reports exact decimal differences, possible resets, or unreported
endpoints. It does not establish drive identity, scope, chronology, or
health. Do not use raw device paths or infer a fault from this alone.

NVMe read/write data-unit counters report rounded-up groups of 1,000
accounted 512-byte units, not exact bytes. An observed delta of `"0"`
means **no change in reported groups**, not zero bytes or no I/O. For
example, two readings of `"1"` can conceal as many as 999 additional
accounted units. A raw counter value of zero means **unreported** and
does not produce an observed zero delta. See the
[libnvme SMART log field definitions](https://manpages.debian.org/unstable/libnvme-dev/nvme_smart_log.2.en.html).


An explicitly selected IIO humidity/temperature report is a separate command,
not part of the default passive plan. Use the [saved-report verifier](peripherals.md#iio-humidity-and-temperature)
only against the independently selected device and digest. It does not qualify
the hardware, start a sample, or indicate Hub UI integration.

To preview this separate command from a captured capabilities file:

```sh
python3 scripts/plan_hub_iio_report.py \
  --capabilities /path/to/capabilities.json \
  --capabilities-sha256 "$EXPECTED_CAPABILITIES_SHA256" \
  --device iio:device2 --timeout-ms 5000
```

Use a digest from the selected device's capabilities capture record, not an
unverified digest supplied alongside the file. The preview accepts only a
matching Linux IIO contract and an explicitly selected device. It shows argv,
a 4 KiB stdout limit for the caller to enforce, and the offline checker to use
with an independently recorded report digest. It does not run the command,
verify device availability, or fall back to raw I²C.

### PCIe reset-method labels preview

Pass `--pcie-reset-methods-device 0000:01:00.0` to
`scripts/plan_board_bringup.py` with the independently selected
capabilities capture and SHA-256. The planner emits a separate,
read-only `eld-engine pcie reset-methods --device BDF` step only when the
capture advertises the exact version-one contract. The caller must
enforce the indicated 8 KiB stdout limit. The default passive plan is
unchanged. The preview does not access hardware, issue a reset, prove
reset effectiveness, or imply that Hub exposes this step in its UI.

### Passive block queue cache labels

The reference handoff plans or validates only, with no SSH, device I/O,
subprocess launch, cache changes, or durability claim:

```sh
python3 scripts/plan_hub_block_cache.py --device nvme0n1 \
  --capabilities /path/to/capabilities.json --capabilities-sha256 <trusted-capabilities-sha256>
```

For a saved report, also pass `--report /path/to/block-cache.json
--report-sha256 <trusted-report-sha256>`. Digests must come from a trusted
selection independent of the files being validated. A digest binds bytes;
it does not authenticate the emitting host. The preview requires the explicit
Linux capability and one whole-disk name, and is never authorization to run.
The two attributes are separate kernel reads. Preserve an observed FUA
`false` exactly; a missing, inaccessible, invalid, or changed result has
no observed value. Do not relabel any of these as measured durability.

The checked-in fixtures came from the pinned Engine build with a read-only
synthetic sysfs and no external network. They do not show any board state or
storage performance. See `tests/fixtures/block-cache/fixture-manifest.json`.

### Passive block discard-limit labels

`python3 scripts/plan_hub_block_discard.py --device nvme0n1 --capabilities
/path/to/capabilities.json --capabilities-sha256 <trusted-digest>` creates an
offline preview only. To validate saved JSON, also supply both `--report` and
`--report-sha256` from independently selected evidence. The helper reads files
only and never runs Engine, SSH, a storage operation, or a board probe.

Preserve canonical decimal strings across the full unsigned 64-bit range.
Observed `"0"` is not unavailable, inaccessible, or invalid. Do not turn
these separate kernel reads into a hardware or durability claim. The fixtures
under `tests/fixtures/block-discard/` are from an exact Engine build reading
synthetic sysfs with no external network, not a physical device.
