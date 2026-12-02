# PCIe device and link diagnostics

## PCIe link information

```sh
./target/release/eld-engine pcie link --device 0000:01:00.0
```

Use the complete PCI domain, bus, device and function for the device you intend to observe. The command reads the kernel's negotiated and maximum link speed and lane width for that device. Missing attributes are reported as unavailable. The speeds are link signaling rates in GT/s, and the maximum values are capabilities. Measuring payload throughput requires a separate test. [Linux PCI sysfs implementation](https://github.com/torvalds/linux/blob/v6.12/drivers/pci/pci-sysfs.c)

`pcie throughput --device BDF --fixture` returns an unavailable error before opening a device. The published stock endpoint-test read, write and copy requests specify a transfer size and flags. The reviewed Linux 6.12 and 6.18 host drivers wait for IRQ completion without a transfer timeout. They perform completion or integrity checks but expose no per-direction timing or completed byte counter. A userspace timeout cannot interrupt that wait. A bounded throughput benchmark requires an identifiable driver ABI with a completion deadline and an exact dedicated endpoint fixture. [Linux 6.12 endpoint-test UAPI](https://github.com/torvalds/linux/blob/v6.12/include/uapi/linux/pcitest.h) · [Linux 6.18 endpoint-test driver](https://github.com/torvalds/linux/blob/v6.18/drivers/misc/pci_endpoint_test.c)

A working radio can appear under a vendor platform driver even when Linux
has no PCI function for it in `/sys/bus/pci/devices`. A platform device path
does not establish how the radio is wired, and an empty PCI inventory cannot
distinguish an unexposed link from a disconnected device. Record the board's
known topology separately. If there is no BDF, report link telemetry as
unavailable rather than guessing a PCI address or reading controller
registers.

## Check expected PCI devices

Use an explicit list from a known board configuration to check PCI enumeration:

```sh
eld-engine inventory --require-pcie 0000:01:00.0=8086:1234,0000:02:00.0
```

This passive check accepts up to 16 unique bus addresses. It reports each as present,
missing, or indeterminate (unavailable, inaccessible, invalid, or changed). A missing
entry requires an available PCI device index. A present entry means the address was
enumerated, not that the expected hardware or driver is healthy. PCI addresses can
change with firmware or hardware configuration. Read the JSON statuses; an absent
device does not by itself make the command exit nonzero. A row with optional expected
vendor and device IDs instead reports `match` or `mismatch` if both IDs are readable,
with expected and observed values; unreadable IDs are indeterminate, not a mismatch.

## Reuse a board profile

Save the following three lines as a regular file and run
`eld-engine inventory --board-profile board.profile`:

```text
eld-board-profile=1
compatible=examplevendor,example-board
require-pcie=0000:01:00.0=8086:1234,0000:02:00.0
```

Replace the example with the exact first root Device Tree `compatible` value and
required devices for the known board. The profile is applied only when that first
value matches; a later shared SoC entry does not qualify. Missing or generic
board evidence produces `unknown` and skips profile PCI checks. This file is
data only, not a script, and cannot be combined with `--require-pcie`.
The `board_check` summary counts passed, failed, skipped and unavailable
requirements. No PCI check is scored for a different or unknown board. A pass
only covers the profile’s passive PCI identity requirements; it is not
performance, reliability or production qualification.

## PCIe health snapshot

```sh
./target/release/eld-engine pcie health --device 0000:01:00.0
```

Writes one versioned JSON object to stdout with the target and its upstream PCI devices. The command reads only allowlisted Linux sysfs attributes. It does not generate load, change settings, or issue resets. Linux may resume a power-managed PCI function or its parent to answer some link reads; skip those reads if the test must preserve runtime suspend. Per-device AER message totals and named categories are separate from root-port hierarchy totals. Counters are decimal strings to preserve exact 64-bit values. An unavailable, inaccessible, or invalid attribute is not a zero. A single snapshot is cumulative, not a before/after measurement or proof that a specific component is faulty.

Each PCI device row reports its observed driver binding. A bound driver can legitimately have no visible module; this does not indicate whether it was built in or separately loaded. A changing or dangling link is not reported as a stable binding.

Use `--sample-ms 1000` to take a second snapshot after a bounded wait (1–60000 ms). No load is generated. The JSON contains both snapshots, the measured interval between sample starts, and a per-observer delta only when boot and sysfs identities match and both driver bindings are stable and agree. This does not detect an unobserved rebind that returns to the same driver between samples. A decrease, a changed category set, or an unavailable counter never becomes an invented zero. Counter deltas show what changed during the interval, not which component caused it.

To assess a board's expected link, add `--min-width 4 --min-speed-gtps 8.0`.
The optional `target_link_expectation` object compares only the selected device's
negotiated values. It reports `below_minimum`, `meets_minimum`, or an observation
state such as `unavailable`. Device maximum capabilities are not used as expected
board wiring. A shortfall is evidence for investigation, and does not on its own
change the command's exit status. Raw Linux values such as a reserved current width of
`0` or speed `Unknown` remain visible in the snapshot, but the expectation
reports them as `unavailable` rather than measuring a shortfall. Linux can
also print `255` for an unknown maximum width; it does not mean 255 lanes.
See the [Linux PCI width definitions](https://github.com/torvalds/linux/blob/v6.8/include/linux/pci.h)
and [sysfs attribute implementation](https://github.com/torvalds/linux/blob/v6.8/drivers/pci/pci-sysfs.c).

### Compare two saved observations offline

Use the same trusted host and device for both captures. Create a private
directory and allow at least one uptime clock tick between captures.

```sh
umask 077
eld-engine pcie health --device 0000:01:00.0 --save-snapshot > before.json
sleep 1
eld-engine pcie health --device 0000:01:00.0 --save-snapshot > after.json
python3 scripts/compare_pcie_snapshots.py before.json after.json
```

The comparison reports the SHA-256 of each supplied file. When a controller
already has trusted capture digests, pass both
`--before-sha256 BEFORE_SHA256 --after-sha256 AFTER_SHA256` to reject
changed or swapped inputs. With no expected digests, the input selection is
`unbound`. Matching the selected bytes does not authenticate the hardware.

Run the examples inside a private directory; do not post the raw snapshots.
Only the opt-in format includes the kernel boot ID and sysfs device/inode
numbers. The comparison omits them and does not access hardware. The
negotiated and maximum link fields must match the snapshot schema, but this
command calculates AER counter differences, not link or throughput trends.
It exits 0
when records can be compared (individual fields may still be unavailable),
2 for incompatible continuity evidence, and 1 for invalid input. It rejects
different boots, overlapping or reversed capture windows, changed observers,
and changed or indeterminate driver bindings. A counter decrease or category
change invalidates that field instead of creating a zero. Matching IDs are a
necessary continuity check, not hardware authentication or proof that no reset
or same-driver rebind happened between captures. A different binding changes
the observation conditions; it does not itself establish a counter reset.
Keep sampling intervals short.

A successful comparison can still have no usable counter evidence. Check
`counter_coverage`: `unavailable` means all fields were unavailable,
`not_comparable` means none were observed and at least one was inaccessible,
invalid, or changed state, and `partial` or `available` require actual
observations. An observed `"0"` is a measured zero increment. It is not
interchangeable with an unavailable counter, and neither certifies link health.
The field totals count observable fields, not error events.

### Saved PCIe AER notices

On the host, pass a saved plain UTF-8 kernel log and an independently known
root-port BDF:

```sh
python3 -B scripts/check_pcie_aer_log.py --log boot.log --observer-bdf 0000:00:01.0
```

This extracts only recognized root-port AER notice lines, with their line
numbers, observer BDF, printed source ID and severity. It does not forward
unrelated log text, read the live kernel, or infer a failing endpoint from
the source ID. Linux can treat a reported bus-00 source ID as unreliable
and consult device status instead. The checker preserves the printed source
ID without resolving it to an endpoint. Bus 00 can still be valid in an
ordinary PCI inventory. [Linux AER source selection](https://github.com/torvalds/linux/blob/v6.6/drivers/pci/pcie/aer.c#L772-L803)
The number of log notices is not a hardware error count.
No matches does not mean zero errors, and unrelated vendor log formats are
not included. An optional `--expected-sha256` pins the saved bytes.
[Linux AER notice format](https://github.com/torvalds/linux/blob/v6.6/drivers/pci/pcie/aer.c#L690-L698)


## Selected PCIe function locality

```sh
eld-engine pcie locality --device 0000:01:00.0
```

Choose a known PCI address. This reads the selected function’s Linux
`numa_node` and `local_cpulist` only. A reported NUMA node of `-1` is
unknown, not node zero. The CPU list is a kernel topology hint, not a
measurement or the process’s allowed CPU mask. The command does not bind
tasks, configure IRQs, benchmark the link, or modify sysfs.

To verify saved stdout offline against the explicitly selected PCI function:

```sh
python3 -B scripts/check_pcie_locality_evidence.py \
  --report locality.json --device 0000:01:00.0
```

Optionally pass the independently selected `--expected-sha256`. A matching
report does not verify hardware identity or infer CPU affinity.


For the development smoke, explicitly select a PCI function on the local
test machine:

```sh
python3 -B tests/hub_passive_smoke.py ./eld-engine --pcie-locality-device 0000:01:00.0
```

This checks the preview, read-only evidence, and independently selected report
digest. An unavailable function exercises the reporting path only, and the
smoke never measures latency, throughput, or CPU affinity.

## Selected PCI function IRQs

`eld-engine pcie irqs --device 0000:01:00.0` reads the Linux IRQ label and
allocated MSI/MSI-X vectors for one BDF. The kernel's standalone IRQ
attribute can name the first MSI vector or the legacy INTx interrupt;
zero means it reports no IRQ in that field. The vector list is separate.
An empty observed list is not the same as an unavailable MSI directory.
These are read-only observations, not proof of interrupt delivery or
an atomic device snapshot. [Linux PCI sysfs ABI](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-bus-pci)

```sh
eld-engine pcie irqs --device 0000:01:00.0 > pcie-irqs.json
sha256sum pcie-irqs.json
python3 -B scripts/check_pcie_irqs.py --report pcie-irqs.json \
  --device 0000:01:00.0 --expected-sha256 "$pcie_irqs_sha256"
```

Keep the capture digest separately from the report. With a known selected
IRQ from the report, see [IRQ affinity](system.md#selected-irq-affinity).

The offline Hub bring-up preview accepts `--pcie-irqs-device 0000:01:00.0`
with a captured capabilities file and independently verified digest. It
proposes a single read-only command without selecting another function or
executing the command. A missing or unrecognized capability is unsupported.
Neither checker authenticates the hardware.

## Selected PCI IOMMU membership

`eld-engine pcie iommu --device 0000:01:00.0` reports the Linux group number,
the sorted PCI members, and the number of non-PCI members for one selected
function. Group 0 is a valid observation. A missing group link is unavailable;
it does not prove IOMMU is globally disabled. If group identity or membership
changes during the read, the command withholds the census. This reports
kernel grouping only. It does not measure or change DMA isolation.

```sh
eld-engine pcie iommu --device 0000:01:00.0 > iommu.json
python3 scripts/check_pcie_iommu.py --report iommu.json --device 0000:01:00.0 \
  --expected-sha256 '<independently recorded SHA-256>'
```

The offline bring-up planner accepts `--pcie-iommu-device 0000:01:00.0`
with a saved capabilities capture. It proposes one read-only command only
when the advertised group contract matches. It does not execute the command,
choose a PCI function or infer DMA isolation.

To compare two saved observations without accessing the device, use:

```sh
python3 scripts/compare_pcie_iommu.py --device 0000:01:00.0 \
  --before before.json --before-sha256 "$before_sha256" \
  --after after.json --after-sha256 "$after_sha256"
```

Both files must match their independently recorded digest and the selected
BDF. The comparison separates added/removed PCI addresses from group numbers
and non-PCI member counts. If either observation is withheld, it reports
`not_comparable` without a membership delta. A group number can change between
boots, and a PCI address is not a hardware identity. This does not verify boot
continuity, non-PCI identity, or DMA isolation.

## Inspect SR-IOV counts on a selected PCI function

```sh
eld-engine pcie sriov --device 0000:01:00.0
```

The command reads the kernel's current VF limit and enabled VF count for the
selected PCI function. Drivers can reduce the reported VF limit. The counts
are read separately, so the tool does not enforce arithmetic between them.
A reported zero means zero; a missing attribute is unavailable and does not
prove the device lacks SR-IOV. The command does not enumerate, enable, disable
or bind virtual functions, or verify isolation or performance.
[Linux PCI sysfs ABI](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-bus-pci)

To validate a saved JSON observation without contacting the device, supply the
same function address and the SHA-256 recorded independently when the report
was captured:

```sh
python3 scripts/check_pcie_sriov_evidence.py --report sriov.json \
  --device 0000:01:00.0 --expected-sha256 "$REPORT_SHA256"
```

This validates structure and byte identity, not hardware identity, live VF
state, or isolation.

## Inspect PCI runtime power management

```sh
eld-engine pcie runtime-pm --device 0000:01:00.0
```

This reads one function's Linux runtime-PM state and accumulated active and
suspended milliseconds. The counters are decimal strings to preserve the full
integer in JSON consumers. The attributes are sampled separately. A zero
counter is distinct from a missing attribute, and the kernel's
`unsupported` or `error` label is distinct from a failed read. This does not
toggle power settings, measure energy or latency, or infer the PCI hardware
power state. [Linux runtime power sysfs ABI](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-devices-power)

Validate saved bytes offline with the same selected function and the digest
recorded independently when the observation was captured:

```sh
python3 scripts/check_pcie_runtime_pm.py --report runtime-pm.json \
  --device 0000:01:00.0 --expected-sha256 "$REPORT_SHA256"
```

Matching bytes do not authenticate the device or prove a physical power state.
Matching BDFs and a valid digest also do not prove that two saved reports
come from the same boot or PCI function registration. Do not subtract these
standalone counters, infer uptime fractions, or report a state transition
between files as if registration continuity had been verified.

For a delta instead, ask the Engine to sample the same pinned registration
twice in one process:

```sh
eld-engine pcie runtime-pm-window --device 0000:01:00.0 --sample-ms 250
```

The requested delay is 1 to 2,000 ms. The Engine checks the boot context and
registration before returning deltas and withholds comparisons after a
registration change, a counter decrease, an unavailable field, or an
out-of-bounds interval. The kernel counters are read separately and returned
as decimal milliseconds, not power, energy, or physical residency. The
command never modifies runtime-PM settings. The existing saved snapshot
checker validates only single snapshots, not window reports.

For saved window JSON, use the separate offline checker with the selector,
requested delay, and independently recorded archive digest:

```sh
python3 scripts/check_pcie_runtime_pm_window.py --report runtime-pm-window.json \
  --device 0000:01:00.0 --sample-ms 250 --expected-sha256 "$REPORT_SHA256"
```

It checks the reported delay and elapsed time when available. If the Engine
withheld the window, those timings remain unknown. It validates the saved
format and bytes, not physical power state or hardware identity.

## Inspect the kernel's PCI reset-method labels (read-only)

```sh
eld-engine pcie reset-methods --device 0000:01:00.0
```

The report preserves the order Linux exposes in `reset_method`. A present but
empty list is distinct from an unavailable attribute. The command does not
access the reset control, change the order, reset a device, or establish that a
reset would be safe or successful.
[Linux PCI sysfs ABI](https://github.com/torvalds/linux/blob/master/Documentation/ABI/testing/sysfs-bus-pci)

To validate a saved report, use the same explicit BDF and the independent
SHA-256 recorded at capture:

```sh
python3 scripts/check_pcie_reset_methods.py --report reset-methods.json \
  --device 0000:01:00.0 --expected-sha256 "$REPORT_SHA256"
```

The checker preserves kernel label order, distinguishes an empty list from
unavailable data, and does not authorize a recovery operation.

### Read the global ASPM policy

Run `eld-engine pcie aspm-policy` to read only the bracketed kernel policy
in `/sys/module/pcie_aspm/parameters/policy`. The result distinguishes
missing or invalid input from an observed `default`. This is a global
setting, not a measurement of any link's power state, residency, energy,
or health. The command does not alter policy or access PCI configuration space.
See the [Linux ASPM implementation](https://github.com/torvalds/linux/blob/master/drivers/pci/pcie/aspm.c)
for the kernel policy labels.

To verify saved bytes offline, use `python3 scripts/check_pcie_aspm_policy.py
--report REPORT.json --expected-sha256 SHA256`. Select the expected digest
independently. A verified report does not authenticate the target, read a
current value, or establish a link power state.

The offline board bring-up planner can preview this standalone command with
`--pcie-aspm-policy` and the exact advertised global capability. It does not
add the observation to the default run, select a link, change policy, or
execute the command.

## Read the kernel-reported PCI power state

```sh
eld-engine pcie power-state --device 0000:01:00.0
```

This reads the selected PCI function’s [Linux `power_state` attribute](https://github.com/torvalds/linux/blob/master/Documentation/ABI/testing/sysfs-bus-pci).
It preserves the kernel’s D-state labels, including explicit `unknown` or `error`, separately from a missing attribute or a changed device registration. This is not a measurement of power draw, a PCIe link state, or the runtime-PM scheduler status. It neither wakes a device deliberately nor writes a power control.

A collector can validate a saved report without resampling the device:

```sh
python3 scripts/check_pci_power_state.py --report power-state.json \
  --device 0000:01:00.0 --expected-sha256 "$EXPECTED_SHA256"
```

Use the digest and BDF from the independently selected capture, not from the
report itself. This verifies byte identity and schema, not the hardware’s
identity or current state.

For an explicit BDF, `plan_board_bringup.py --pci-power-state-device BDF`
can preview this fixed command when the Engine advertises the matching
contract. The preview neither executes the command nor checks for hardware.

## Read the PCI D3cold policy bit

```sh
eld-engine pcie d3cold-policy --device 0000:01:00.0
```

This reads the selected function’s [Linux `d3cold_allowed` attribute](https://github.com/torvalds/linux/blob/master/Documentation/ABI/testing/sysfs-bus-pci).
An observed `allowed: true` means the kernel policy permits D3cold if other requirements are met. It does not show that the function is currently in D3cold or can complete a suspend/resume cycle. A false reading is distinct from unavailable, invalid, or changed registration. The command never writes the policy or measures power.

For saved evidence, use `python3 scripts/check_pci_d3cold_policy.py
--report d3cold.json --device BDF --expected-sha256 SHA256`, with a digest and
BDF supplied independently of the report. The offline check does not verify
the hardware's identity or resample the device.

For an explicit BDF, `plan_board_bringup.py --pci-d3cold-policy-device BDF`
previews this read when the Engine advertises the matching policy-only
contract. It does not run the check or imply that the device enters D3cold.
