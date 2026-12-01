# Engine hardware smoke checklist

Record the Engine commit, binary hash, board model, kernel and firmware before
interpreting a result. Run only checks that are available in that build and
within the approved test scope. Use `unavailable` for unsupported telemetry and
`not run` for missing fixtures or permissions; neither is a pass.

| Test | Evidence to retain | When to run |
| --- | --- | --- |
| ARM64 OpenWrt startup and passive inventory | Verified binary hash, exit status, capabilities and a fresh `qualify passive` evidence file matching stdout | Frozen smoke candidate; no workload. |
| Reported image build and kernel labels | A private inventory evidence file and a check against an independently supplied profile. Record match, mismatch, or incomplete; do not treat a matching label as proof of flashed bytes. | Optional separate development run after baseline smoke; see [profile check](#optional-image-label-check). |
| PCIe passive inventory and link | Observed BDF, IDs, driver, negotiated speed/width, and counter availability. Compare IDs only with an independently known board profile. If the target has no enumerated PCIe endpoint, record unavailable. | Frozen candidate; use `eld-engine pcie health --device BDF` only for a confirmed enumerated target. Skip link reads if the test cannot tolerate a [kernel-initiated resume](pcie.md#pcie-health-snapshot). |
| PCIe window and counter comparison | Observer-specific increments or explicit non-comparable status. Record `counter_coverage`: exit 0 can mean comparable records with all counters unavailable. CI distinguishes that case from observed zero and covers changed boot/device/binding and counter decreases. Never induce hardware errors, reset, or rebind during passive smoke. | Separate development build; use `--sample-ms` for a passive window or two opt-in saved snapshots for offline comparison. |
| Linux CPU, memory and I/O pressure | Preserve unavailable separately from observed zero and CPU `full` as not applicable. The offline checker refuses a series that differs from its approved count or gap. | Separate development build. Two passive samples with a 100 ms gap are enough for scope and report validation, not a performance test. See [pressure series](system.md#bounded-passive-pressure-series). |
| Global Transparent Huge Pages settings | Compare the selected kernel labels against the command output; independently bind the saved report digest. Preserve a missing attribute separately. This does not measure allocations or set policy. | Separate optional run with `passive_thp_policy`; see [THP check](system.md#read-the-global-thp-policy). |
| Thermal cooling state | Match the selected device and report digest; distinguish unavailable fields and ordinal current/max state. No RPM, airflow or throttling conclusion. | Separate optional development run; see [cooling-state smoke](#optional-cooling-state-smoke). |
| CPU frequency policy | Scope and digest for the selected policy; record separate driver-reported and hardware frequencies. Unavailable hardware frequency is not zero. | Separate development build with `passive_cpufreq_policy`; see [selected CPU policy](system.md#read-one-cpu-frequency-policy). |
| Linux powercap inventory | Exact inventory digest and selected powercap zone; preserve inaccessible, unavailable and numerical zero separately. Never raise privileges just to populate the result. | Separate development run on a host that exposes powercap; see [saved powercap inventory](power.md#read-saved-linux-powercap-inventory). |
| Block-device counters | Keep one selected name and exact report digest. Track reported fields without assuming absent fields are zero. | Separate optional development run; see [block counters smoke](#optional-block-counter-smoke). |
| Selected block counter window | Retain selected name, report digest, observed sample interval and continuity status. Check cumulative deltas separately from the in-flight gauge. | Opt-in development check only; see [block window smoke](#optional-block-window-smoke). |
| SATA negotiated link speed | Preserve the three independent fields and their statuses. Bind the saved report to one selected topology link and digest. | Separate optional development run; see [SATA link smoke](#optional-sata-link-smoke). |
| USB connection speed | Keep the selected topology ID, report digest, and exact observation status. Reject a different ID or digest. Link speed is not measured throughput. | Separate optional development run; no USB endpoint traffic. See [selected USB link smoke](#optional-usb-link-smoke). |
| Logical I2C adapter label | Verify the selected logical bus, saved stdout digest and exact label status; an absent adapter differs from a registered adapter without a readable label. Do not use this to infer a response from any peripheral. | Separate optional development check with `passive_i2c_adapter_label`; no scanning or traffic. See [adapter label](peripherals.md#read-one-i2c-adapter-label). |
| hwmon voltage | Bind a selected sensor/channel and digest, preserve signed millivolts and distinguish observed zero from unavailable. | Separate optional development run; see [voltage smoke](#optional-hwmon-voltage-smoke). |
| Instantaneous hwmon power | Record the documented sensor/channel, binary and device identity, CLI exit status, report digest, and verifier result. Record unavailable separately from an observed zero. | Separate, explicitly selected development run; see [selected power channel](#optional-hwmon-power-check). |
| HDMI connector observation | Retain the selected DRM connector, raw JSON and capture digest. Distinguish disconnected from unavailable; mode names are advertised, not measured. | Separate optional development run; no mode changes or capture. See [HDMI smoke](#optional-hdmi-connector-smoke). |
| NVIDIA GPU health | PCIe identity, reported metrics and unsupported fields. Run the synthetic collector-to-CLI check first; it does not establish physical results. | Separate NVIDIA lab host; no active GPU workload in passive smoke. |
| Local RDMA port labels | Save selected port JSON with a source digest and preserve the outer port status and individual attribute statuses. The offline checker must reject a different port. No claims about switch fabric, physical Ethernet line rate, or throughput. | Separate optional passive run on an approved lab host with a known device and port; see [RDMA port check](network.md#passive-local-rdma-port). |
| NIC peer and NVMe health | Matching sender and receiver receipts, separate route lookups, counters and measured behavior on an isolated link with a controlled peer; read-only NVMe health from an explicitly identified controller. Check saved SMART page and offline decode digests when a separate capture exists. Storage writes require a dedicated scratch path and separate scope. | Separate fixture run; not a prerequisite for baseline OpenWrt smoke. |

Keep raw output and the evidence validation result. Clean only the run's own
temporary copies. A successful smoke result is not a performance or reliability
qualification.

[PCIe](pcie.md) · [GPU](gpu.md) · [Networking](network.md) ·
[Storage](storage.md) · [Evidence handoff](hub-evidence.md)

For a separate development run, the board bring-up preview can include one
explicit NIC window and one explicit NVMe controller if the Engine advertises
both, for example `plan_board_bringup.py --network-interface eth0
--network-sample-ms 1000 --nvme-controller nvme0` with the usual capability,
run ID, and evidence path arguments. Nothing is run by the preview. Unsupported
is distinct from not requested; neither probe is part of the frozen baseline.
A requested `--cpufreq-policy policy0` appears only if the captured
capabilities advertise it. It is a separate command, not an option appended
to `qualify passive`. Keep its saved output separate from the qualification
evidence and do not use it to infer throttling.

### Optional NIC PCI mapping preview

Pass `--network-pci-interface eth0` to `plan_board_bringup.py` along with its
usual inputs. The preview lists one standalone, read-only mapping command
only if the deployed Engine advertises the matching capability. It does not
run the command or schedule a PCIe follow-up. This option is separate from
`--network-interface` and its sampled link health window. See the
[PCI mapping evidence contract](hub-evidence.md#selected-interface-pci-mapping).

### Optional hwmon voltage smoke

On a separately approved host, select the known sensor and channel:

```sh
python3 -B tests/hub_passive_smoke.py /absolute/path/to/eld-engine \
  --voltage-sensor hwmon0 --voltage-channel 0
```

This adds one selected read-only sample. The saved output must match the
selected sensor/channel and digest; a wrong channel must be refused.
No rail mapping, scaling or power-health claim is made. This is not part
of the frozen OpenWrt baseline.

### Optional block counter smoke

On a separately approved Linux host, select a known kernel block name:

```sh
python3 -B tests/hub_passive_smoke.py /absolute/path/to/eld-engine \
  --block-stats-device sda
```

This adds one selected sysfs read to the passive development suite. The
captured report must match the selected device and digest; the checker
must reject it for a different device. It never measures throughput,
issues disk I/O, or infers attachment continuity across captures.
This does not replace the frozen OpenWrt baseline.

### Optional block window smoke

```sh
eld-engine storage block-window --device sda --sample-ms 250
```

Use a kernel block name confirmed on the selected host. For a usable
comparison, expect `status: observed`, `continuity:
same_boot_diskseq_and_sysfs_inode`, and `throughput_measured: false`.
Archive the exact JSON privately with its SHA-256. A successful process
exit with `status: not_comparable` is not a continuity pass. Missing
`diskseq` is expected on some kernels; do not substitute the single
snapshot result for a confirmed window.

**Verified development results:** each ran without privileges, direct
block-device access or a generated workload. These are smoke results,
not performance or health qualification.

| Host | Kernel / selected device | Result |
| --- | --- | --- |
| Ubuntu 22.04 x86-64 | Linux 6.8 / `sda` | 250 ms observed; continuity matched and all 17 fields were reported. |
| Ubuntu 24.04 ARM64, Banana Pi BPI-R3 | Linux 6.12.47 / `mmcblk0` | 250 ms observed; continuity matched and all 17 fields were reported. |
| OpenWrt 23.05 snapshot, IPQ5332 AP-MI01.7 | Linux 5.4.213 / `mmcblk0` | `not_comparable`: `diskseq_unavailable`; no counters or deltas. The expected refusal passed, not the sampling window. |

The Ubuntu x86-64 sample used development commit
`e8fefa589a2208c9f6d03a982e31bfad1f07627f`. Both boards used the same
static ARM64 binary built from `a4d51a6a1f49be1ab3a564679f781f514c7dac4f`.
An OpenWrt system with a different kernel may expose `diskseq`; this sample
does not establish availability across all OpenWrt images.

### Optional SATA link smoke

On a separately approved Linux host, select a known topology link:

```sh
python3 -B tests/hub_passive_smoke.py /absolute/path/to/eld-engine \
  --sata-link link1
```

This adds one read-only libata link snapshot to the passive development
suite. The saved output must match the independently digested capture
and the selected link; a different link must be rejected. Unknown limits
remain unavailable. No throughput test or disk command is run.
This does not replace the frozen OpenWrt baseline.

### Optional cooling-state smoke

On a separately approved Linux host with a known cooling device, pass its
canonical name explicitly:

```sh
python3 -B tests/hub_passive_smoke.py /absolute/path/to/eld-engine \
  --thermal-cooling-device cooling_device0
```

This adds one read-only ordinal state observation to the passive development
suite. The captured capability must match and the saved report must bind to
the selected device and digest; the verifier must reject a different device.
The status is reported explicitly even when unavailable. This does not
evaluate physical cooling, change state, or replace the frozen board baseline.

### Optional USB link smoke

On a separately approved Linux host with a known USB device, select its
canonical topology ID explicitly. Replace the example ID and binary path:

```sh
python3 -B tests/hub_passive_smoke.py /absolute/path/to/eld-engine \
  --usb-link-device 1-3.2
```

This adds one read-only link-speed snapshot to the passive development
suite. The preview must advertise the exact capability, the saved report
must match the requested ID and digest, and wrong-ID and wrong-digest
checks must fail. The harness reports unavailable states explicitly;
an evidence check is not a claim that an arbitrary physical USB link
was observed. No bandwidth test or automatic USB selection is done.
This is not part of the frozen OpenWrt baseline.

### Optional PCIe plan/evidence smoke

For a separate development run, pass a known, approved local PCIe BDF and an
absolute path to a trusted Engine build. Replace the sample BDF with the one
identified for your test fixture:

```sh
python3 -B tests/hub_passive_smoke.py /absolute/path/to/eld-engine \
  --pcie-health-device 0000:00:00.0
```

This adds a 5 ms, two-read passive PCIe check to the standard smoke suite.
It checks that the saved evidence matches the planned device and that an
otherwise identical plan with a different interval is rejected. Without the
flag the suite does not select a PCIe device. Passing this check does not prove
that AER counters are exposed, that no errors occurred, or that PCIe throughput
was measured. Do not substitute this development test for the frozen OpenWrt
baseline.

### Optional RDMA port smoke

On a separately approved host, replace the device and port below with
the known test fixture's values:

```sh
python3 -B tests/hub_passive_smoke.py /path/to/eld-engine --rdma-device mlx5_0 --rdma-port 1
```

The smoke test requires the matching capability, checks the selected
read-only command, and binds its saved output to the supplied port and
digest. An unavailable port is a negative-path test, not physical fabric
qualification. The check sends no network traffic and does not measure
throughput or Ethernet line rate. It is not in the frozen board baseline.

### Optional HDMI connector smoke

On a separately approved Linux host, identify the intended DRM connector
from the lab setup. Replace the example name and check that the exact Engine
build advertises `passive_hdmi_connector` with schema 1. Then capture once:

```sh
work=$(mktemp -d)
eld-engine hdmi connector --connector card1-HDMI-A-1 > "$work/hdmi.json"
sha256sum "$work/hdmi.json"
```

Record the digest at capture time and retain it separately. On the controller,
use that recorded digest, not a new hash of the received file:

```sh
python3 -B scripts/check_hdmi_connector.py --report hdmi.json \
  --connector card1-HDMI-A-1 --expected-sha256 "$RECORDED_SHA256"
```

The verifier must refuse a different connector or altered bytes. If the
connector reports `disconnected`, record the observation; if it is
`unavailable`, don't count that as a hardware pass. Neither outcome verifies
active timing, HDMI signal quality, or capture delivery. This optional check
does not replace or expand the frozen OpenWrt smoke test. To exercise the
preview-to-verifier path in one local development run, use
`python3 -B tests/hub_passive_smoke.py /path/to/eld-engine --hdmi-connector card1-HDMI-A-1`.
See the
[display guide](display.md#hdmi-connector-observations-and-capture-delivery).

### Optional image label check

On the separately approved target, record the binary identity and capture
a fresh private report with the development build:

```sh
work=$(mktemp -d)
eld-engine inventory --evidence-json "$work/inventory.json"
```

After a successful exit, retain the report and the expected labels from the
image build or board team **separately**. Do not create the expected labels
from the target report. Check the saved report on the controller:

```sh
python3 -B scripts/check_inventory_profile.py \
  --inventory inventory.json --profile expected.json
```

For OpenWrt, the optional `distribution_build_id` is the reported build
revision. Keep it separate from `distribution_version`, `kernel_release`,
and any DMI firmware version. Use [the profile format](system.md#check-explicit-platform-expectations)
and inspect the JSON status rather than treating exit zero as a match.
An older capture without the label is incomplete if the profile requires it.
Never substitute this optional check or a development binary for the
frozen ARM64 board smoke packet.


### Optional hwmon power check

Run this separately from the frozen OpenWrt baseline, only if the board or
driver documentation identifies an approved sensor and channel. Check the
Engine capabilities for `passive_hwmon_power` first. If the capability does
not exist, record not run. Replace these example selectors with the approved
ones; do not sweep channels to discover readings.

```sh
work=$(mktemp -d)
eld-engine hwmon power --sensor hwmon0 --channel 1 > "$work/power.json"
```

Only after a successful command, record the SHA-256 of the saved stdout on
the target. Keep that record separately when transferring the report to
the controller. Check the transferred report with the
[offline verifier](power.md#read-one-hwmon-power-channel), using the recorded
digest and exact selectors. Record the verifier status and any reading in
microwatts. A valid unavailable report confirms the reporting path only;
it does not establish sensor support or physical power. One observed sample
does not establish calibration, whole-board power, or a trend.

### Optional USB link-window smoke

This is separate from the frozen ARM64 OpenWrt baseline. Use the exact
development binary only on an approved test host, and select one already
attached USB device from its known topology. Do not unplug, reset, or
generate traffic. Confirm the binary advertises
`passive_usb_device_link_window` before running it.

```sh
work=$(mktemp -d)
eld-engine usb link-window --device "$USB_TOPOLOGY_NAME" --sample-ms 250 \
  > "$work/usb-window.json"
sha256sum "$work/usb-window.json"
```

On the controller run the [saved-report checker](peripherals.md#observe-one-usb-link-over-a-short-window)
with the target's independently recorded digest, selector, and interval.
Record `observed` or `not_comparable` explicitly. A refusal validates only
the reporting path. An observed speed is a cached kernel value, not
throughput, permanent identity, or a test of physical re-enumeration.

Recorded development smoke, both non-root with a 250 ms requested window:

| System | Kernel-reported speed before / after | Scope |
| --- | --- | --- |
| Ubuntu 22.04 x86-64 PC | 1.5 / 1.5 Mbit/s | One attached device |
| Banana Pi BPI-R3, Ubuntu 24.04 ARM64 | 5000 / 5000 Mbit/s | One attached device on topology `2-1`; same observed sysfs registration |

Both exact saved reports passed offline digest and selection validation. The
BPI-R3 run did not mount or write to the device. A positive physical sample
on OpenWrt is still unverified; fixture tests model changed registration
without live hotplug.

### Optional VM event counter smoke

This is a separate read-only check, not a requirement for the existing
USB or storage smoke. Use an independently selected Engine binary for
the authorized test board. Confirm its checksum and that it advertises
`passive_vmstat_reclaim`. Run as a regular user:

```sh
umask 077
work=$(mktemp -d)
eld-engine capabilities > "$work/capabilities.json"
eld-engine memory vmstat > "$work/vmstat.json"
sha256sum "$work/vmstat.json"
```

Retain the hash independently of the file transfer. On the verification
host, run the [saved VM counter checker](system.md#read-vm-reclaim-and-swap-counters)
and record which counters were observed or unavailable. Absence of a
specific aggregate can be normal on an older kernel; do not substitute a
per-zone count for it. This check does not create pressure, derive rates,
or assess memory health.

### Optional two-read VM event window

Use the same independently selected binary and checksum procedure, but
require the `passive_vmstat_window` capability. Keep this distinct from
the single snapshot and from any USB or storage smoke. No test workload
is needed:

```sh
umask 077
work=$(mktemp -d)
eld-engine capabilities > "$work/capabilities.json"
eld-engine memory vmstat-window --sample-ms 250 > "$work/vmstat-window.json"
sha256sum "$work/vmstat-window.json"
```

Record the board model, firmware and kernel, binary digest and report digest.
Keep the report digest separately from the file transfer. On the verification
host, run [the offline checker](system.md#read-vm-reclaim-and-swap-counters).
An observed window must preserve the 250 ms request and report at least that
much monotonic time between the two read starts. Record which counters were
observed, unavailable, invalid or decreased. A counter with no change is a
valid zero delta; absence, invalid input and a reset are not zero.
If the boot cannot be matched, retain the explicit refusal without counters
rather than marking the board as having passed the window test. This smoke
test does not establish throughput, cause memory pressure, change the board,
or prove continuity from the saved file alone.

### Optional ECC controller window

Only run this check when the intended board and memory controller are
known. Read `eld-engine inventory` and the board's documented
configuration; do not assume `mc0` exists or that a controller implies
ECC is enabled. Do not load drivers, inject errors, reset any counters
or change the board to make this check pass.

Use the independently checksum-verified binary. Select one known
controller explicitly, then capture one short window:

```sh
umask 077
work=$(mktemp -d)
# Set EDAC_CONTROLLER to the controller selected from inventory first.
: "${EDAC_CONTROLLER:?select one known EDAC controller}"
eld-engine capabilities > "$work/capabilities.json"
eld-engine ram edac --controller "$EDAC_CONTROLLER" --sample-ms 250 > "$work/edac-window.json"
sha256sum "$work/edac-window.json"
```

Retain the digest separately from the file transfer. Run the
[offline EDAC checker](system.md#selected-memory-controller-error-trends)
with the intended controller and capture digest. A compared window is
evidence only for the reported corrected and uncorrected counters.
Record missing data or possible reset separately; a controller that
cannot be observed does not pass a physical ECC check.
