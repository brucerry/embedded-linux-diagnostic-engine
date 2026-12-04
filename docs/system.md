# System inventory, CPU, memory and pressure

## Bring-up inventory

`eld-engine inventory` prints a read-only JSON summary of process architecture,
Linux kernel release, distribution, and model or firmware fields exposed by
Device Tree or DMI. It does not scan the network, read machine IDs or serial
numbers, or execute a system configuration file. The architecture describes
the executable, not a claim about the physical board under emulation.
Unavailable, inaccessible, and invalid observations stay separate.

Inventory reports the first specific device-tree compatible label as
`device_tree_primary_compatible` when present. This is the label supplied by
the running device tree, not independent board identity. Missing, unreadable
and invalid labels remain distinct. Comparisons against older captures that
lacked this field report it as not comparable.

The reported `distribution_build_id` is the optional `BUILD_ID` label from
`os-release`, separate from `VERSION_ID`, the kernel release, and any DMI
BIOS version. On OpenWrt it can distinguish builds with the same release
label. It is neither an image digest nor a signature. Older evidence
without the label remains comparable for the other fields.

## Read one kernel module's labels

`eld-engine kernel module --name xhci_pci` reads only the selected
module's `version` and `srcversion` in sysfs. The fields can be absent
independently. They describe labels exposed by the running kernel, not
device firmware, a loaded binary digest, or proof that a module operates
correctly. The command does not load modules, read module parameters, or scan
other modules. Start with a module name already observed in a
[PCIe driver binding](pcie.md). [Linux sysfs module ABI](https://github.com/torvalds/linux/blob/master/Documentation/ABI/stable/sysfs-module)

Use the optional development smoke to check the command preview and
digest-bound receipt for one named module:

```sh
python3 -B tests/hub_passive_smoke.py ./eld-engine --kernel-module xhci_pci
```

A missing module or missing labels exercise the reporting path, not module
operation. The smoke never loads a module.

## Read the running kernel taint flags

`eld-engine kernel taint` reads the Linux kernel's diagnostic bitmask. It
reports the exact mask and separates documented and unmapped bit positions.
Zero means no bits were set in this read, not that the board is healthy.
A set bit can provide context for triage; it does not identify the cause,
time or current presence of a bug. The command does not read kernel logs
or set flags. [Linux kernel taint reference](https://docs.kernel.org/admin-guide/tainted-kernels.html).

For a saved result, verify the exact bytes and recompute the bit lists with
`python3 -B scripts/check_kernel_taint_evidence.py --report taint.json --expected-sha256 SHA256`.
Use a digest recorded separately when the capture was selected. This offline
check does not authenticate the target or assign a cause.

## CPU and RAM

```sh
eld-engine cpu --duration-ms 500
eld-engine ram --duration-ms 500 --buffer-kib 1024
```

The CPU test measures single-threaded 32-bit integer throughput. The RAM test
copies between two buffers of the selected size. Both are active local loads:
use short runs on a lab board and interpret results in the context of its power,
cooling and firmware configuration. See [automatic stress](stress.md#automatic-stress) for
a longer or combined run.

## Read host resource inventory

`eld-engine inventory` also reports online CPU and NUMA node counts and the
kernel's total and available memory. Measurements come from the visible Linux
sysfs and procfs, not container resource limits or a performance test. Observed
values are decimal strings; absent or unreadable files are not zero counts.
The thermal section reports zone type and temperature in millidegrees Celsius,
with at most 32 thermal zones and explicit truncation or unavailable status.
It reads recognized sysfs thermal attributes without changing trips, fans, or policy.
Add `--thermal-sample-ms 1000` for two passive snapshots and per-zone
temperature differences (1–60,000 ms). A replaced, unlabelled or unavailable
zone is not comparable. The interval is monotonic, and no load is started.
The memory EDAC section reads per-controller corrected and uncorrected counters
when exposed by Linux, plus the optional seconds since initialization or reset.
DIMM or unattributed breakdowns are not added to controller totals. A snapshot
is not proof of continuity between reads; an empty controller
list is not proof of zero errors or that the hardware lacks ECC. The Engine never
resets counters or injects errors.
CPU frequency observations list up to 32 kernel policies and distinguish
scaling-reported frequency from hardware-reported current frequency when
available. Limits and changing clocks are not evidence of thermal throttling.
Where the kernel exports thermal event counters, the Engine reports
per-logical-CPU observations. Package events can be replicated across CPUs and
are never summed. They are cumulative observations, not current throttle state.
Powercap observations report separate parent and child energy counters and their
wrap range in microjoules where accessible. They are not instantaneous watts;
zones can overlap and are never summed. No power limits or counters are changed.

## Save an inventory evidence file

```sh
eld-engine inventory --board-profile board.profile --evidence-json ./inventory-evidence.json
```

The optional file uses evidence schema v1 and contains the same inventory
object printed to stdout, wall-clock start and finish in Unix milliseconds,
and monotonic elapsed milliseconds. Wall-clock values are device-reported,
may drift or move backwards, and are null for times before the Unix epoch.
The parent directory must exist. Use a private directory: the file is created
with owner-only access and never replaces an existing file or follows a
final-component symlink. Check the command’s exit status before consuming the
file; an interrupted or failed write may leave a partial file. This passive
evidence is not a signed attestation or hardware qualification.

### Read one hwmon temperature channel

```sh
eld-engine hwmon temperature --sensor hwmon0 --channel 1
```

Select a known Linux hwmon index and channel for the board under test. This
reads only its `temp1_input` (or the selected channel up to 32) and reports
a signed raw value with unknown unit. Some thermistor/ADC drivers expose
voltage rather than Celsius in temperature-named files. Do not convert the
reading or use it against a temperature threshold without independently
checking the driver and channel. [Linux hwmon ABI](https://docs.kernel.org/6.6/hwmon/sysfs-interface.html)
The command does not enumerate sensors or write thresholds.
A sensor index is local to a boot and is not a hardware identifier. An absent,
inaccessible, invalid or replaced observation is not an observed temperature.
Use an explicit sensor from the platform documentation or local sysfs.

To validate a saved stdout capture offline on the controller:

```sh
python3 -B scripts/check_hwmon_temperature_evidence.py \
  --report sensor.json --sensor hwmon0 --channel 1
```

Use `--expected-sha256` if the controller has independently selected the
capture digest. A verified report records what the device reported; it
does not verify the unit, sensor calibration, or hardware identity. Older
development captures carrying a Celsius label are interpreted as raw values.

For the development smoke, explicitly select a known local channel:

```sh
python3 -B tests/hub_passive_smoke.py ./eld-engine --temperature-sensor hwmon0 --temperature-channel 1
```

The preview and smoke require schema 2 with an unknown unit. They correlate the
selected command and digest without interpreting a Celsius value or testing
thermal health.

### Inspect one saved thermal zone

```sh
eld-engine inventory --thermal-sample-ms 1000 --evidence-json ./thermal.json
python3 -B scripts/check_inventory_thermal.py --inventory thermal.json --zone thermal_zone0 \
  --expected-wait-ms 1000
```

Choose a zone reported for that device. This offline check validates the two
snapshots and their reported arithmetic. It distinguishes a zone that wasn't
reported from a reported one with no comparable value. It never discovers a
sensor, starts a workload, or treats matching labels as proof of the same
physical sensor across runs. Use `--expected-inventory-sha256` to match an
independently selected report digest. The optional wait setting checks the
requested interval from your run plan, not exact scheduling or physical
sensor accuracy.

### Compare saved inventories

```sh
python3 scripts/compare_inventory_evidence.py --before baseline.json --after after-update.json
```

This offline comparison reports changes in observed kernel, distribution,
model and DMI firmware labels. A field missing in either capture is
`not_comparable`, even when both captures report it unavailable. Use
`--expected-before-sha256` and `--expected-after-sha256` together if
independent expected digests are available. Capture order is supplied by
the caller, not inferred from the device clocks. The tool does not claim
the files describe the same board, establish boot continuity, or compare
dynamic readings such as free memory or temperature.

### Check explicit platform expectations

Supply an independently selected JSON profile for the board or image under test:

```json
{"schema_version":1,"expected":{"kernel_release":"6.6.1","dmi_firmware_version":"v1.2"}}
```

```sh
python3 scripts/check_inventory_profile.py --inventory after-update.json --profile expected.json
```

Use exact reported labels (not patterns) and only select fields your design
actually exposes. The result is `match` when every selected label matches,
`mismatch` when at least one observed label differs, and `incomplete` when
no observed label differs but at least one cannot be compared. A successfully
parsed evaluation exits zero for all three outcomes; consumers must check
the JSON status. This is not a firmware measurement, a board identity check,
or a hardware qualification.

## Read one hwmon fan channel

```sh
eld-engine hwmon fan --sensor hwmon0 --channel 1
```

Choose the device's current hwmon index and fan channel explicitly. The
command reads just `fanN_input` and reports RPM as an exact decimal string
when observed. Zero RPM is an observation, not a cooling failure verdict;
an absent tachometer reports unavailable. No PWM, fan control, or load is
applied. Indices can change after reboot.
[Linux hwmon fan ABI](https://docs.kernel.org/hwmon/sysfs-interface.html#fans)

Review saved output offline with the selected sensor and channel:

```sh
python3 -B scripts/check_hwmon_fan_evidence.py --report fan.json --sensor hwmon0 --channel 1
```

An optional independently recorded SHA-256 binds the exact report bytes.
This does not authenticate the device or assess cooling health.

To verify the planner, Engine output, and offline receipt for one selected
channel on a development machine, run the optional smoke:

```sh
python3 -B tests/hub_passive_smoke.py ./eld-engine --fan-sensor hwmon0 --fan-channel 1
```

An unavailable channel exercises the reporting path only; it is not a fan or
cooling qualification. A measured zero remains a separate observation.

## Read one thermal trip point

```sh
eld-engine thermal trip --zone thermal_zone0 --trip 0
```

Reads one selected thermal zone's kernel trip type, temperature threshold
and hysteresis in millidegrees Celsius when exposed by the
[Linux thermal sysfs interface](https://docs.kernel.org/driver-api/thermal/sysfs-api.html).
The fields are read separately; a registered zone does not imply that the
requested trip exists. The kernel's `THERMAL_TEMP_INVALID` placeholder
(`-274000`) is marked invalid, not shown as a configured temperature.
This does not write thermal policy, measure current
temperature, validate a safety threshold or trigger a trip.

Verify a saved report without sampling a host using
`python3 scripts/check_thermal_trip.py --report trip.json --zone thermal_zone0 --trip 0 --expected-sha256 SHA256`.
Select the zone, trip and digest independently of the report.

With verified saved capabilities, add
`--thermal-trip-zone thermal_zone0 --thermal-trip-index 0` to
`scripts/plan_board_bringup.py`. This previews only one standalone command;
it does not run it or change the default batch.

## Read one thermal cooling device

```sh
eld-engine thermal cooling --device cooling_device0
```

Select a current cooling-device index. This reads its type, current state,
and maximum state from Linux thermal sysfs. The states are driver-defined
levels, not degrees, RPM, or throughput. A nonzero state does not prove
throttling or a hardware fault; a zero state does not prove the device is
cool. Fields are read separately; missing remains distinct from zero.
The command never writes a cooling state.
[Linux thermal sysfs ABI](https://docs.kernel.org/driver-api/thermal/sysfs-api.html)

To review saved output without the target:

```sh
python3 -B scripts/check_thermal_cooling_evidence.py --report cooling.json --device cooling_device0
```

When available, pass `--expected-sha256` from the trusted capture record.
Validation does not infer throttling, eligibility for stress, or identity.

## Read CPU thermal throttle events

```sh
eld-engine thermal throttle --cpu 0
```

Reads two Linux sysfs event counters for one explicitly selected logical
CPU, where the kernel exposes the Intel thermal-throttle interface.
The count is cumulative since kernel initialization, not a live
throttling flag or temperature. Do not sum package counts across CPUs or
compute a delta across boots. Unsupported targets report unavailable,
not zero. The command does not read MSRs, reset counters, or start load.
[Linux Intel thermal throttle interface](https://docs.kernel.org/admin-guide/thermal/intel_thermal_throttle.html)

To validate one saved snapshot without the device:

```sh
python3 -B scripts/check_cpu_throttle_evidence.py --report throttle.json --cpu 0
```

For an exact byte match, use the independently recorded
`--expected-sha256`. The saved report does not establish boot continuity or
package membership. The checker does not calculate deltas or totals for
several logical CPUs.

## Read kernel CPU availability

```sh
eld-engine cpu availability
```

Reads the Linux [CPU availability lists](https://docs.kernel.org/admin-guide/cputopology.html)
as separate observations, not an atomic snapshot. An empty observed list
is different from an unavailable or malformed attribute. The kernel’s
offline list can include IDs outside its supported CPU configuration;
it is not computed as present minus online. This command does not report
the current process’s affinity or change CPU state.

To check a previously saved JSON report offline, use
`python3 scripts/check_cpu_availability.py --report cpu.json --expected-sha256 SHA256`
with a digest selected independently of the file. Counts come from each
observed list; no comparison between masks or affinity claim is inferred.

With a capability capture and independently selected digest, the
`scripts/plan_board_bringup.py --cpu-availability` option previews the
standalone command. It does not run it or include it in the default batch.

## Read topology labels for one logical CPU

```sh
eld-engine cpu topology --cpu 0
```

Reports the selected logical CPU's separate [kernel topology labels](https://docs.kernel.org/admin-guide/cputopology.html):
package, die, core, and thread siblings. A kernel `-1` ID is reported
as unavailable rather than as a numeric label, distinct from zero and from
a missing attribute. Some architectures supply defaults, so these labels do
not verify physical topology, online state or process affinity.

To verify a saved report offline without sampling the host, use
`python3 scripts/check_cpu_topology.py --report topology.json --cpu 0 --expected-sha256 SHA256`
with independently selected CPU and digest.

With a capability capture and independently selected digest, use
`scripts/plan_board_bringup.py --cpu-topology-cpu 0` to preview the
standalone command without running it or adding it to the default batch.

## Read one CPU cache entry

```sh
eld-engine cpu cache --cpu 0 --index 0
```

Reports the selected logical CPU and cache index using the
[Linux cacheinfo attributes](https://github.com/torvalds/linux/blob/master/drivers/base/cacheinfo.c).
An index is not itself a cache level. Levels, types, size, line size and
sharing lists are separate readings. Kernel sizes reported in KiB are
converted to bytes; unavailable attributes are not reported as zero.
There is no cache load, latency or bandwidth measurement.

Saved reports can be checked offline with
`python3 scripts/check_cpu_cache.py --report cache.json --cpu 0 --index 0 --expected-sha256 SHA256`.
Select the CPU, index and digest independently of the report.

With a capability capture and independently selected digest, add
`--cpu-cache-cpu 0 --cpu-cache-index 0` to
`scripts/plan_board_bringup.py` to preview this standalone command. The
preview does not run the command, assess performance or change the default batch.

## Read one CPU frequency policy

```sh
eld-engine cpufreq policy --policy policy0
```

Unlike the broader inventory, this reads only the selected policy and
includes its minimum scaling limit. All frequencies are in kHz.
`scaling_cur_freq` commonly reflects the last setting requested by the
driver, not a hardware measurement. `cpuinfo_cur_freq` is reported
separately when the kernel exposes it; no fallback substitutes one for
the other. Fields are read independently and do not diagnose throttling.
No governor, frequency or policy settings are changed.
[Linux CPU frequency guidance](https://docs.kernel.org/admin-guide/pm/cpufreq.html)

Validate saved output without the target with
`python3 -B scripts/check_cpufreq_policy_evidence.py --report frequency.json --policy policy0`.
An independently recorded `--expected-sha256` can select exact bytes.
The checker does not infer hardware frequency from driver output or assess
thermal throttling from independent samples.

## Read CPU frequency residency

```sh
eld-engine cpufreq stats --policy policy0
```

This reads only one policy's kernel frequency statistics when available:
total transitions and time in each recorded frequency in kHz. The
residency values are cumulative kernel user-time ticks, not elapsed
wall-clock measurements. They may restart when kernel statistics reset.
The fields are separate reads, so the report makes no continuity or
throttling claim. A measured zero remains distinct from unavailable data.
No statistics are reset and no governor settings are changed.
[Linux CPUFreq statistics](https://docs.kernel.org/cpu-freq/cpufreq-stats.html)

Validate a saved report with
`python3 -B scripts/check_cpufreq_stats_evidence.py --report frequency-stats.json --policy policy0`.
For exact byte selection, pass an independently recorded `--expected-sha256`.
An accepted report is not proof of device identity, a counter delta, or
a thermal-throttling diagnosis.
For a non-executing bring-up plan, supply the captured capability record
and `--cpufreq-stats-policy policy0` to `scripts/plan_board_bringup.py`.

## Read the global THP policy

```sh
eld-engine memory thp-policy
```

Read the bracketed active options from the top-level Linux Transparent
Huge Pages `enabled` and `defrag` sysfs settings. Each is reported
independently as observed, unavailable, inaccessible, or invalid. These
sequential readings do not measure THP allocations, indicate an individual
process's behavior, or cover per-size settings. They do not read or change
the reserved HugeTLB pool. The command does not modify settings or add load.
[Linux THP settings](https://docs.kernel.org/admin-guide/mm/transhuge.html)

To validate a saved report on a controller, supply the independently
recorded SHA-256. This verifies the bytes and structure, not the target or
actual allocations.

```sh
python3 -B scripts/check_thp_policy_evidence.py --report thp.json \
    --expected-sha256 "$THP_SHA256"
```

## Read a selected HugeTLB pool

```sh
eld-engine memory hugepages --size-kib 2048
```

Select a page size supported by the target. The per-size sysfs
`nr_hugepages` read is the **total** pool, including surplus pages. It is
not the persistent-pool setting read from `/proc/sys/vm/nr_hugepages`.
For example, total 8 and surplus 3 describe 5 persistent pages if sampled
at the same instant; do not add surplus to total. `free_hugepages` can
include pages committed to reservations, so neither that count nor an
inferred unreserved count guarantees a process can allocate pages.

Counts are pages, not bytes. The four values are read independently, not
as an atomic snapshot, so the checker preserves each observation without
deriving counts or enforcing arithmetic across them. Missing is not zero.
The command does not allocate memory, change kernel limits, or inspect
transparent huge pages.

For an already saved report, validate it against the independently selected
pool size and expected report SHA-256. A missing or changed pool has no
counter table. This checks the saved bytes, not the target or allocation.

```sh
python3 -B scripts/check_hugetlb_evidence.py --report hugetlb.json \
    --size-kib 2048 --expected-sha256 "$HUGETLB_SHA256"
```

[Linux HugeTLB pools](https://docs.kernel.org/admin-guide/mm/hugetlbpage.html) ·
[Linux 6.6 sysfs read implementation](https://github.com/torvalds/linux/blob/v6.6/mm/hugetlb.c#L3490-L3503)

To validate saved output on the analysis machine, use the same selected
size and optionally a separately recorded digest:

```sh
python3 scripts/check_hugetlb_evidence.py --report hugetlb.json --size-kib 2048
```

This checks the report structure and preserves observed zero, unavailable
counters, and an unavailable pool as distinct states. It does not verify
device identity or allocation capacity.

Exercise the preview, bounded CLI report and offline verifier for one
explicitly selected pool:

```sh
python3 -B tests/hub_passive_smoke.py ./eld-engine --hugetlb-size-kib 2048
```

An observed or unavailable pool can satisfy the evidence path. Neither
outcome proves allocation capacity, and the smoke does not allocate pages.

## Passive Linux pressure snapshot

`eld-engine pressure` reads the CPU, memory and I/O files under
`/proc/pressure` once, without starting a workload or registering a kernel
trigger. The JSON preserves the three percentage windows as decimal strings
and exact cumulative stall time in microseconds. Missing resources are
separate from observed zero. System CPU `full` is not applicable even if
the kernel exposes its backward-compatibility zero. This is system-level
pressure, not a per-process measurement or a benchmark result.
See [Linux Pressure Stall Information](https://docs.kernel.org/accounting/psi.html).

### Bounded passive pressure series

Use an isolated run ID and a fresh evidence path:

```sh
eld-engine qualify passive --include-system-health \
  --pressure-series-samples 2 --pressure-series-gap-ms 100 \
  --run-id 0123456789abcdeffedcba9876543210 \
  --evidence-json /tmp/eld-pressure.json
```

The count is 2–8 and the requested pause between samples is 100–1000 ms.
Pressure is system-wide kernel telemetry. The command adds waits and reads,
not a workload, and cannot establish which process caused the stalls.
A reported zero is different from unavailable telemetry; system CPU
`full` is not applicable.

For Hub handoff, pass the two pressure options and `--feature system-health`
to `scripts/plan_hub_passive.py` with captured capabilities, the chosen run ID,
and the evidence path. The preview does not execute the command. Keep the
plan, stdout, and evidence together: `scripts/check_hub_evidence.py --plan`
checks that the count and gap match the approved plan, and validates the
values without interpreting them as a health or performance rating.

For standalone `eld-engine pressure` or `eld-engine pressure series` output,
use `scripts/check_pressure_evidence.py` with the saved report and a SHA-256
recorded independently when selecting the evidence. Specify
`--evidence snapshot` for a snapshot. For a series captured with two samples
and a 100 ms gap, use:

```sh
python3 -B scripts/check_pressure_evidence.py --report pressure-series.json \
  --expected-sha256 "$SELECTED_REPORT_SHA256" --evidence series \
  --expected-samples 2 --expected-gap-ms 100
```

This checks the saved bytes and requested plan without contacting the device,
authenticating the report origin, or interpreting pressure as a performance result.

## Selected memory-controller error trends

```sh
eld-engine ram edac --controller mc0
eld-engine ram edac --controller mc0 --sample-ms 1000
```

The first command reads only the selected controller's Linux EDAC counter
attributes. The second waits 1–2000 ms and takes another observation in
the same process. It withholds differences on a changed controller,
decreasing counter, missing reset age, or reset age too short to establish
continuity across the measured window. The reset-age clock has one-second
resolution. This is not atomic kernel telemetry or proof that the memory is
healthy. An observed zero is not the same as missing EDAC data. Engine
neither loads a driver nor accesses the write-only reset control. The
broader `inventory` already lists visible EDAC controller totals.
[Linux EDAC ABI](https://docs.kernel.org/6.18/admin-guide/abi-testing-files.html#abi-file-testing-sysfs-devices-edac)


For a selected controller in saved passive qualification, add
`eld-engine qualify passive --edac-controller mc0` or preview that option
with the host-side passive planner. This option takes a single snapshot
and adds no sleep. Omit it for the default report. Evidence correlation
matches the named controller to the requested one but does not
authenticate the hardware.

For offline validation, save the first command's stdout and transfer it to
the host running the checker:

```sh
eld-engine ram edac --controller mc0 > edac.json
python3 scripts/check_edac_health_evidence.py --report edac.json --controller mc0
```

Pass `--expected-sha256` with a digest obtained from a trusted capture to
bind the exact file bytes. The checker preserves the reported availability
and exact decimal counters. It does not authenticate the device or assess
memory health, and it accepts neither sampled windows nor DIMM/rank detail.

For a two-read window, use the separate hash-bound checker:

```sh
eld-engine ram edac --controller mc0 --sample-ms 1000 > edac-window.json
sha256sum edac-window.json
python3 -B scripts/check_edac_window.py --report edac-window.json \
  --controller mc0 --expected-sha256 "$edac_window_sha256"
```

Obtain the expected digest independently from the verified capture.
The checker recomputes deltas and validates reported reset-age conditions.
It cannot independently prove controller continuity or hardware identity,
and a matched file is not a memory health assessment.

To preview the standalone window from saved capabilities, use
`scripts/plan_board_bringup.py` with `--edac-window-controller mc0`
and `--edac-window-ms 1000`. This is separate from `--edac-controller`,
which selects a single snapshot in passive qualification. The planner
does not access a controller, run the window or write evidence. A
controller app can run the one returned command after validating the
selected controller and bounded wait, enforce the 4,096-byte output
limit and verify the saved result with the checker above.

Use `eld-engine ram edac --controller mc0 --location dimm0` to record
one explicitly selected DIMM or rank and the controller's unknown-location
counts. The controller totals already include errors counted in those
details. Do not add the details to the totals or require an exact sum
across separate live reads. Location detail is a single observation
and cannot be combined with the time-window option.

## Read DMI firmware labels

```sh
eld-engine board firmware
```

This command makes three separate, bounded reads of Linux DMI BIOS labels:
vendor, version and the reported date text. It does not read serial numbers,
UUIDs, EFI variables, firmware contents, or Secure Boot state. It does not
authenticate firmware or interpret the date label. A device-tree-only board
or container may expose none of the fields; each field reports its own status.
On those targets, use the board inventory for device-tree model and compatible
labels instead. Neither label is a bootloader version. Use `--board-firmware`
in the board bring-up planner to add this read-only command to a preview; the
planner does not run it or claim firmware fields will exist on the target.
[Linux DMI sysfs driver](https://github.com/torvalds/linux/blob/master/drivers/firmware/dmi-id.c)

## Read the Linux clocksource

```sh
eld-engine kernel clocksource
```

The command reads Linux's current timekeeping source, the list exposed by
`clocksource0`, and the current source again. Reads are separate. Agreement means
the label matched at both reads, not uninterrupted continuity, accuracy,
stability or successful time synchronization. The command never writes a
sysfs setting.
[Linux clocksource implementation](https://github.com/torvalds/linux/blob/master/kernel/time/clocksource.c)

Check saved JSON with `python3 scripts/check_kernel_clocksource.py --report clocksource.json`.
Use `--expected-sha256` with a separately recorded digest to also check the
selected bytes. The checker does not sample hardware.

## Read kernel uptime

```sh
eld-engine boot uptime
```

This command reads the current procfs view of `/proc/uptime` once and emits its
elapsed value as a decimal string in centiseconds. It does not export aggregate
CPU idle time, a wall-clock boot timestamp, or a boot identifier. Containers can
have a different view from the physical host; use the same target context for
each capture. Missing, inaccessible and malformed readings are reported
separately from an observed zero.

To verify a saved capture against a separately recorded digest, use
`python3 scripts/check_boot_uptime.py --report uptime.json --expected-sha256 "$EXPECTED_SHA256"`.
A match validates the bytes and fields, not the board or any reboot history.

## Read memory and swap capacity

```sh
eld-engine memory capacity
```

This read-only command reports selected system-wide gauges from one bounded
`/proc/meminfo` read: usable RAM, estimated available RAM, configured swap, free
swap, swap cache, and optional compressed/original zswap sizes. Values are bytes.
Missing kernel fields remain unavailable, even when another gauge is zero.
These gauges can overlap, do not show per-process usage, and do not measure
paging rate or pressure; use `memory vmstat` or `pressure` for those other views.
[Linux procfs memory fields](https://docs.kernel.org/filesystems/proc.html#meminfo)

To validate a saved report offline against a separately recorded, trusted digest:

```sh
python3 scripts/check_memory_capacity_evidence.py --report capacity.json \
    --expected-sha256 "$EXPECTED_SHA256"
```

The check validates the saved schema and digest. It does not sample the board,
authenticate its origin, or interpret memory pressure.
Use `--memory-capacity` in the board bring-up planner to include this command
in a preview based on previously collected Engine capabilities. The planner
does not execute the command.

## Read VM reclaim and swap counters

Run `eld-engine memory vmstat` to read a single, bounded snapshot of
Linux's system-wide [`/proc/vmstat` counters](https://www.kernel.org/pub/linux/docs/man-pages/book/man-pages-6.11.pdf).
It reports swap-in and swap-out pages, pages scanned by direct reclaim
and kswapd, major page faults, and OOM kills where the kernel exposes
those exact fields. Each observed value is a decimal string. An absent
field is unavailable, not zero, and older per-zone counters are not
substituted for the aggregate. This does not run a workload, calculate
a rate, or attribute pressure or faults to a process or container.

To verify a saved JSON snapshot without sampling a host again, keep its
expected SHA-256 separately and run on the verification host:

```sh
python3 -B scripts/check_vmstat_evidence.py --report vmstat.json \
  --expected-sha256 "$vmstat_sha256"
```

A matching digest verifies the selected bytes, not the machine, boot, or
sampling time. Do not subtract two standalone snapshots to infer a rate
without independently established continuity and monotonic timing.

For an in-process comparison, run:

```sh
eld-engine memory vmstat-window --sample-ms 250
```

The wait must be 1 to 2,000 ms. This command reads the same open proc file
twice, checks the boot ID across both reads without reporting the ID, and
reports the monotonic interval between read starts. Missing fields,
invalid fields, and counters that decreased or reset are not converted
into deltas or rates. If the boot cannot be matched, the whole window is
not comparable. The window observes existing activity and applies no load.

To validate a saved window offline, pass its trusted SHA-256 alongside the
file. The checker recomputes exact integer deltas and validates the
reported status and interval. It does not independently prove continuity,
sample the device, or infer a rate.

```sh
python3 -B scripts/check_vmstat_window.py --report vmstat-window.json \
  --expected-sha256 "$vmstat_window_sha256"
```

For a controller preview, pass `--vmstat-window-ms 250` to
`scripts/plan_board_bringup.py` together with the captured capabilities
JSON and its expected SHA-256. Only a compatible, explicitly requested
window produces the standalone `selected_vmstat_window` command. The
preview does not run it or write evidence. A controller may run that
command separately, save at most 4,096 bytes of stdout, and use the
offline checker above. Preserve an unavailable or non-comparable result
as such, not as zero or as a performance result.

## Selected IRQ affinity

`eld-engine irq affinity --irq 42` reads one named Linux IRQ's configured
and kernel-reported effective CPU lists. Choose an IRQ that belongs to
the intended device; 42 is an example, not a default. The lists are
separate reads, not an atomic sample or a throughput test. A missing
effective list is not inferred from the configured list. The command
does not write any affinity settings.

[Linux IRQ affinity documentation](https://docs.kernel.org/core-api/irq/irq-affinity.html)

To verify a capture offline, record its SHA-256 at capture time and
retain the digest independently of the report transfer:

```sh
eld-engine irq affinity --irq 42 > irq-affinity.json
sha256sum irq-affinity.json
python3 -B scripts/check_irq_affinity.py --report irq-affinity.json \
  --irq 42 --expected-sha256 "$irq_affinity_sha256"
```

The checker binds the selected IRQ and exact bytes. It does not
authenticate the device or assess routing health.

The bring-up planner can preview this command with
`--irq-affinity-number 42` and a hash-bound capabilities capture.
It does not auto-select an IRQ, run the command or write evidence.
Use the planned output limit (240 KiB), and retain the selected IRQ
and capture digest for the independent checker.

## Selected IRQ counts

`eld-engine irq counts --irq 123` reads one numeric IRQ row from
`/proc/interrupts` and reports each named CPU's cumulative count as a decimal
string. Zero is a reported count, not a missing row. An IRQ absent from the
kernel's report is `unavailable`; CPU columns that aren't listed are not inferred.
This is one procfs read, not an atomic comparison, rate measurement, or
association with a particular device. Use a known local IRQ, not the example
number, and compare it separately with PCI labels and affinity.

```sh
eld-engine irq counts --irq 123 > irq-counts.json
python3 scripts/check_irq_counts.py --report irq-counts.json --irq 123 \
  --expected-sha256 '<independently recorded SHA-256>'
```

The offline Hub bring-up preview accepts `--irq-counts-number 123` only with
a matching captured capability contract. It does not choose an IRQ, read
procfs, or run the proposed command.

## Selected EDAC memory scrub rate

```sh
eld-engine ram edac-scrub-rate --controller mc0
```

This reads the selected controller’s [legacy Linux `sdram_scrub_rate` attribute](https://docs.kernel.org/next/admin-guide/abi-testing.html#abi-sys-devices-system-edac-mc-mc-sdram-scrub-rate).
The result distinguishes observed zero bytes per second, a missing attribute,
and the kernel’s `-1` unavailable sentinel. It does not start or reconfigure
scrubbing, assess memory coverage, or read separate CXL scrub controls.

For offline readback, use `python3 scripts/check_edac_scrub_rate.py --report
scrub.json --controller mc0 --expected-sha256 SHA256` with the selected controller
and digest obtained independently of the report. It does not resample hardware.

For a non-executing bring-up preview, use
`scripts/plan_board_bringup.py --edac-scrub-rate-controller mc0` with the
usual capability capture and independent digest. The preview requires the exact
v1 legacy attribute contract and stays outside the default passive batch. It
does not check controller availability, start scrubbing, or validate coverage.

### Read scheduler capacity for one logical CPU

```sh
eld-engine cpu capacity --cpu 0
```

This reads the selected CPU's optional Linux sysfs `cpu_capacity` value. It
reports the kernel scheduler scale, not CPU frequency, measured throughput, or
verified physical topology. Missing or unreadable evidence is not zero. No
setting is changed and no workload is run.

To verify saved evidence offline without sampling a host, use the CPU and
SHA-256 obtained independently from your capture record:

```sh
python3 scripts/check_cpu_capacity.py --report cpu0-capacity.json --cpu 0 --expected-sha256 "$REPORT_SHA256"
```

### Read CPU idle driver and governor

```sh
eld-engine cpu idle-driver
```

Reads Linux's current CPUIdle driver and governor labels. The result identifies
which governor attribute was read; the read-only variant is preferred when
available. Missing labels are not reconstructed from the CPU model. Reads are
separate, do not change policy, and do not measure idle residency or power.
See the [kernel CPUIdle guide](https://docs.kernel.org/admin-guide/pm/cpuidle.html)
for the difference between a driver and a governor.

To verify a saved report without reading sysfs again, pass its independently
recorded digest:

```sh
python3 scripts/check_cpu_idle_driver.py --report idle-driver.json --expected-sha256 "$REPORT_SHA256"
```

### Read the Linux SMT snapshot

```sh
eld-engine cpu smt
```

Reads the kernel's SMT activity and control policy as separate observations.
An enabled policy does not itself establish that sibling threads are active.
On kernels that expose a numeric setting, the policy label retains the
configured thread limit as a decimal string. A missing interface is reported
as unavailable. The diagnostic does
not change policy, verify physical topology, or assess vulnerability status.
See the [Linux kernel SMT interface](https://kernel.org/doc/html/v6.5/admin-guide/hw-vuln/l1tf.html).

The saved report can be checked offline against an independently selected digest:

```sh
python3 scripts/check_cpu_smt.py --report smt.json --expected-sha256 "$EXPECTED_SHA256"
```

## Read one CPU idle accounting snapshot

```sh
eld-engine cpu idle-accounting --cpu 0 --state 2
```

Reads `usage`, `time` (microseconds) and `rejected` for the explicitly
selected Linux CPUIdle state. Values are cumulative kernel accounting,
read separately, not hardware-measured residency or a benchmark.
Missing attributes are unavailable, not zero. The command does not
change the CPU idle policy. See the [Linux CPUIdle documentation](https://docs.kernel.org/admin-guide/pm/cpuidle.html#representation-of-idle-states).

To check a saved report offline, supply the expected SHA-256 and the CPU and
state selected when it was collected. The checker does not resample the host.

```sh
python3 scripts/check_cpu_idle_accounting.py --report idle.json \
  --expected-sha256 "$EXPECTED_SHA256" --cpu 0 --state 2
```

## Read one CPU idle-state descriptor

```sh
eld-engine cpu idle-state --cpu 0 --state 2
```

Select a logical CPU and its kernel idle-state index. If the kernel exposes the
state, the command reads its label, declared exit latency and target residency
in microseconds, and that CPU's state-disable flag. The fields are separate
reads. A zero latency is an observed value, not a missing field. Target residency
is a policy parameter, not the time the CPU actually spent idle. No frequency,
power, or residency measurements are collected, and no settings are changed.

A saved report can be verified offline against an independently recorded selector
and SHA-256:

```sh
python3 scripts/check_cpu_idle_state.py --report idle-state.json --cpu 0 --state 2 --expected-sha256 "$REPORT_SHA256"
```

## Read the calling thread's placement

```sh
eld-engine cpu self-placement
```

This read-only command reports `Cpus_allowed_list` and `Mems_allowed_list` from
Linux `/proc/thread-self/status` for the thread running Engine. It does not
select another PID, change affinity or memory policy, or measure performance.
An invocation launched under a service, container, or restricted affinity can
see fewer CPUs than the system inventory. The memory-node list is the allowed
set, not where pages are currently allocated. Missing, inaccessible, and
malformed fields are reported separately rather than as zero or empty lists.
