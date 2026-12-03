# Storage benchmarks and health

## Storage

Select an existing writable directory and a size of 1–64 MiB. The command creates a uniquely named regular file with owner-only permissions, writes the requested payload sequentially, then reads and verifies the same byte count. Exclusive creation protects existing files. The command removes the scratch file on success or a handled error and reports the path if removal fails.

```sh
./target/release/eld-engine storage --dir /path/to/writable-directory --size-mib 16
./target/release/eld-engine storage --dir /path/to/writable-directory --size-mib 16 --sync
```

The write and read rates are separate. Writes go through buffered filesystem I/O. With `--sync`, write timing includes `sync_data()` on the file. Reads are page-cache eligible and include payload verification. The output measures this filesystem path, including its caching and writeback behavior. The size budget covers application payload bytes, and filesystem metadata and device writeback can add physical I/O. `--timeout-ms` accepts 1–60000 and defaults to 10000.

## Passive NVMe controller status

`eld-engine storage nvme-health --controller nvme0` reads the named
controller's Linux sysfs state, transport, model and firmware revision.
It does not read serial numbers, SMART or media-error logs, open raw devices,
change controller state, or benchmark storage. A live controller state does
not certify drive health.

To validate the saved status on a controller machine, retain the selected
NVMe name and independently recorded capture digest:

```sh
python3 -B scripts/check_nvme_controller_evidence.py --report nvme.json \
  --controller nvme0 --expected-sha256 "$RECORDED_SHA256"
```

An unavailable observation can pass file validation. The kernel controller
name is not a persistent physical identity or a SMART result.

## Decode a previously captured SMART log

`eld-engine storage nvme-smart-decode < captured-smart-log.bin` reads exactly
512 bytes of raw NVMe SMART / Health Information log page 02h from standard
input. Supply a finished file, not a live device path, a growing stream, or
text/JSON. The Engine does not collect the log or open an NVMe device.
The output includes warning bits, composite Kelvin temperature (zero left
uninterpreted as null), normalized spare fields (reserved values are null),
and the raw vendor endurance estimate, which can exceed 100. The 128-bit
counters are exact decimal strings. The data units read and written are
rounded-up groups of one thousand 512-byte units, not exact byte totals.
Their raw zero means unreported, unlike a zero critical-warning mask.
No health verdict is inferred. Keep capture time, controller identity, log
identifier, controller/namespace scope, and a digest of the raw page with
the capture; the raw page does not authenticate them. See the
[NVM Express Base Specification 2.0e](https://nvmexpress.org/wp-content/uploads/NVM-Express-Base-Specification-2.0e-2024.07.29-Ratified.pdf),
SMART / Health Information log.

### Verify a saved SMART decode

After decoding a saved regular file to JSON, verify the copy against the digest
recorded at capture and verify the decoded values against the raw bytes:

```sh
python3 scripts/check_nvme_smart_evidence.py \
  --page captured-smart-log.bin --report decoded-smart.json \
  --expected-sha256 "$CAPTURE_SHA256"
```

The receipt binds the raw page and decoded report by hash. It does not certify
the original capture, controller identity, or drive health. The verifier
does not open device nodes or start I/O against the controller.

## Passive MMC wear observations

`eld-engine storage mmc-health --card mmc0:0001` reads the named
MMC card's cached kernel sysfs `pre_eol_info` and `life_time` when
the MMC driver exposes them. The integers are raw device codes. They
are not fresh readings, exact wear percentages, a health verdict, or
estimated time to failure. Linux only populates those cached fields
for supported Extended CSD revisions (revision 7 or later), so a zero
can also be an unpopulated value on an older card. The tool preserves
zero as a raw observation without interpreting it as healthy. SD cards
are not supported by this command. No block device is opened, no MMC
command is sent, and no serial number is collected. See the Linux
[MMC attribute definitions](https://github.com/torvalds/linux/blob/master/drivers/mmc/core/mmc.c).

A host-side consumer can validate the saved JSON without opening a card:

```sh
python3 scripts/check_mmc_health_evidence.py --report mmc.json --card mmc0:0001
```

Pass `--expected-sha256` if the controller already has a trusted file digest.
The checker binds the report to the selected card identifier and preserves
raw field availability. It does not confirm the source device or infer wear
from raw codes, including zero.


When capabilities advertises `passive_mmc_health` schema 1, the same
cached observation can be included in a qualification report with
`eld-engine qualify passive --mmc-card mmc0:0001`. The selection is opt-in
and can appear in the observation timeline. Use
`scripts/plan_hub_passive.py --mmc-card ID` with verified capabilities to
produce fixed arguments without running them. The offline evidence checker's
`--plan` option requires the resulting MMC observation to match that exact
card. It does not authenticate the device or establish wear.

To compare saved cached raw codes from two captures selected by the operator:

```sh
python3 -B scripts/compare_mmc_health_evidence.py \
  --before baseline.json --after follow-up.json --card mmc0:0001
```

Use both expected SHA-256 flags to enforce independently selected inputs.
The report separates unchanged and changed codes from incomparable fields.
A matching Linux card address does not establish card identity or continuity;
a changed raw code does not quantify wear or predict failure. The offline
comparison issues no MMC commands.

## Passive SATA link speed

```sh
eld-engine storage sata-link --link link1
```

Select an actual libata topology link from `/sys/class/ata_link`; a port
multiplier may expose a name such as `link1.0`. The JSON keeps negotiated
link speed, the libata limit, and the hardware limit separate and reports
unknown values as unavailable. No disk is opened and no workload, SMART
transaction or throughput measurement is performed. A Linux link name is
not a persistent drive identity. [Linux libata ABI](https://github.com/torvalds/linux/blob/v6.8/Documentation/ABI/testing/sysfs-ata)

For a saved report, bind the selected link and independently recorded digest:

```sh
python3 -B scripts/check_sata_link_evidence.py --report sata-link.json \
  --link link1 --expected-sha256 "$SATA_LINK_SHA256"
```

A valid negotiated rate with both limits unavailable is a valid observation.
Linux can print `<unknown>` for a limit that it cannot express as a supported
SATA speed. The report does not infer a cause, a zero limit, or a drive fault.

## Passive block I/O counters

```sh
eld-engine storage block-stats --device nvme0n1
```

Choose a device name in `/sys/block`. This reads one kernel-maintained
counter snapshot without opening the block device. Counts are decimal strings
so saved JSON can preserve large values; sector counts use 512-byte units
regardless of drive block size. Older 11- and 15-field layouts omit newer
counters instead of reporting zero. These are not a workload, observed
throughput, or disk-health result. [Linux block statistics](https://docs.kernel.org/block/stat.html)

To validate a captured snapshot without reading a device, compare it with an
independently recorded digest and the selected device:

```sh
python3 -B scripts/check_block_stats_evidence.py --report block-stats.json \
  --device nvme0n1 --expected-sha256 "$BLOCK_STATS_SHA256"
```

## Passive block queue profile

```sh
eld-engine storage block-queue --device nvme0n1
```

Reads selected queue geometry and rotational flag from Linux sysfs without
opening the drive. Logical and physical block sizes and minimum/optimal I/O
sizes are separate byte measurements. A zero I/O-size hint is unavailable,
not a zero-byte transfer size. The reported rotational flag can be
configured and is not proof of media type. Use it alongside, not in place
of, the [kernel counter snapshot](#passive-block-io-counters).
[Linux block queue ABI](https://docs.kernel.org/block/queue-sysfs.html)

Validate saved queue evidence using the selected device and independently
recorded file digest:

```sh
python3 -B scripts/check_block_queue_evidence.py --report block-queue.json \
  --device nvme0n1 --expected-sha256 "$BLOCK_QUEUE_SHA256"
```


For a development smoke test on an explicitly selected local device:

```sh
python3 -B tests/hub_passive_smoke.py ./eld-engine --block-queue-device nvme0n1
```

The smoke test checks the recommended command, stdout size and receipt, then
rejects a different device or digest. It never opens the disk, runs a disk
workload, or adds this check to the default passive suite.

### Compare two saved block counter snapshots

```sh
python3 scripts/compare_block_stats_evidence.py --device sda \
  --before before.json "$BEFORE_SHA256" before-receipt.json "$BEFORE_RECEIPT_SHA256" \
  --after after.json "$AFTER_SHA256" after-receipt.json "$AFTER_RECEIPT_SHA256"
```

Each file is capped at 4 KiB. Supply independently recorded SHA-256 pins for
both the reports and their capture receipts. Each receipt contains exactly
`schema` (integer 1), `device`, `target` and `attachment` (64-character
lowercase hex tokens from the collection controller), `boot_id` (canonical
lowercase UUID), `boottime_ns` (positive decimal-string monotonic nanoseconds
within that boot), and `report_sha256` (the selected report digest).
The controller must establish continuity when collecting the reports; do
not derive the tokens from a device name such as `sda` or fabricate them
after capture. The comparison matches these caller-provided records; it
does not independently authenticate the device or establish capture history.

The result keeps exact decimal deltas for comparable cumulative counters.
A decreasing counter yields no delta, optional fields present on only one
side are not comparable, and `in_flight` is a gauge with before/after values.
This command does not sample a device, infer hardware health, or measure
throughput.

### Sample a short block counter window

```sh
eld-engine storage block-window --device nvme0n1 --sample-ms 250
```

This opt-in command reads Linux sysfs twice for one explicitly selected
whole-disk name, with a requested wait between 1 and 2,000 ms. It never
opens the block device or generates I/O. The observed interval is
monotonic time between sample starts and may exceed the requested pause.

The two snapshots must agree on the boot, kernel disk generation
(`diskseq`), and resolved sysfs device-directory identity. The command
rechecks those identifiers around each read. Older kernels that omit
`diskseq` return `not_comparable` without deltas; the single-snapshot
`block-stats` command remains available. Matching generation is a
same-instance check, not proof that counters cannot reset. Decreasing
cumulative counters produce no delta and `in_flight` stays a gauge.
This window does not establish throughput, drive health, or fleet identity.

Validate a saved window against the selected device, requested wait, and a
separately recorded SHA-256:

```sh
python3 scripts/check_block_window_evidence.py --report window.json \
  --device nvme0n1 --sample-ms 250 --expected-sha256 "$EXPECTED_WINDOW_SHA256"
```

The validator accepts a well-formed refusal as `not_comparable` without
counters. A valid saved report establishes its format and pin, not the
origin or health of the hardware.

### Preview a block window for a controller

With a saved `eld-engine capabilities` JSON file and its independently selected
SHA-256, preview one explicit command without touching a device:

```sh
python3 scripts/plan_hub_block_window.py --capabilities capabilities.json \
  --capabilities-sha256 "$CAPABILITIES_SHA256" --device mmcblk0 --sample-ms 250
```

The preview returns an argument array and the saved-report checker inputs. It
does not run the Engine or prove kernel support. After a separate, authorized
capture, bind its digest to `scripts/check_block_window_evidence.py`. A valid
`not_comparable` report is still a refusal, not a measurement.

### Prepare a saved window for controller import

`scripts/import_block_window_evidence.py` takes the same saved capabilities
path and digest, explicit device, and interval as the preview, plus `--report`
and `--report-sha256`. It emits one versioned JSON receipt for the exact
selection. Keep the selected hashes from an independent record, not from
untrusted report claims. A refusal has a reason, not a counter field count.
The receipt refers to saved files; it does not authenticate their origin,
verify hardware identity, dispatch a command, or claim measured throughput.

## Passive block queue cache labels

`eld-engine storage block-cache --device nvme0n1` emits a small JSON report
for one explicit whole block device name. It reads the kernel's
`/sys/block/<device>/queue/write_cache` and `queue/fua` attributes separately.
`write_back` and `write_through` are kernel policy labels; FUA is the queue's
reported Force Unit Access support, where observed `false` is distinct from an
unavailable label. An unexpected value, invalid device link, or changing
queue identity is not interpreted as zero, false, or unchanged.

This diagnostic does not open the block device, issue I/O or flushes, modify
cache settings, or demonstrate actual durability or power-loss behavior.

## Passive block discard limits

`eld-engine storage block-discard-limits --device nvme0n1` reads three
Linux queue attributes for an explicitly selected whole block device:
`discard_granularity`, `discard_max_hw_bytes`, and `discard_max_bytes`.
It reports separate granularity, hardware limit, and configured limit
observations in bytes. Observed values are exact decimal strings, so
a consumer can preserve the full range without rounding in JavaScript.
An observed zero is not the same as unavailable, inaccessible or invalid.
These are separate kernel reads, not a simultaneous measurement or a
test of the underlying hardware.

The command never opens the block device, changes queue settings,
or issues discard, UNMAP, TRIM, zeroing, or writes. See the
[Linux block queue sysfs documentation](https://www.kernel.org/doc/html/v5.7/block/queue-sysfs.html).

## Passive zoned block queue labels

`eld-engine storage block-zoned --device nvme0n1` accepts one explicit Linux
whole-disk name. It reads `zoned`, `nr_zones`, `max_open_zones`, and
`max_active_zones` under the selected disk's sysfs queue. The model is reported
as `none`, `host_aware`, or `host_managed`. Counts are exact decimal strings;
a missing or malformed field is not zero. On a kernel-reported zoned device,
an observed zero for either limit has the kernel ABI's no-limit meaning. That
interpretation does not apply to a non-zoned device or to an unavailable label.

These are separate kernel reads, not an atomic snapshot, an enumeration of
individual zones, or a test of actual zone availability. The command does not open
the device, issue zone commands, or change settings. See the
[Linux sysfs block ABI](https://raw.githubusercontent.com/torvalds/linux/v6.12/Documentation/ABI/stable/sysfs-block).

To validate a saved report without running the diagnostic, use
`scripts/plan_hub_block_zoned.py` with the selected whole-disk name,
saved capability JSON and its independently recorded SHA-256.
Add `--report` and `--report-sha256` together to validate saved output.
Without a report the tool prints a plan only; it never runs the command.
The verified report keeps observed, missing, invalid and inaccessible
values separate. It labels an observed zero limit as no reported limit
only when a zoned model was also observed. This is not an authenticated
device identity or a runtime availability check.

## Passive block I/O scheduler

`eld-engine storage block-scheduler --device nvme0n1` reads one whole disk's
Linux `queue/scheduler` attribute. For a bracketed list, the bracketed label
is the active choice and the ordered list shows what the kernel advertised
at that instant. A bare `none` is reported separately as `none_only`;
that form does not publish a list of selectable schedulers. Missing or
malformed output is not treated as either kind of `none`.

This command does not open the selected block device, issue I/O, load a
module, change the scheduler or benchmark performance. See the
[Linux sysfs block ABI](https://raw.githubusercontent.com/torvalds/linux/v6.12/Documentation/ABI/stable/sysfs-block).

To validate saved output, run `python3 -B scripts/plan_hub_block_scheduler.py`
with the selected disk name, saved Engine capabilities, and the recorded
SHA-256 of those capabilities. Pass `--report` and `--report-sha256` together
to check a saved report. Without those options it prints a non-executing plan.
The verifier rejects mismatched disks or digests and a claimed active
scheduler that is not in the listed choices. It does not sample a host.

### Block queue transfer limits

`eld-engine storage block-transfer-limits --device nvme0n1` reports four
Linux kernel queue labels for one explicit whole disk. The configured request
cap and hardware transfer cap come from the kernel's KiB values and are
reported as bytes. The maximum segment size is already in bytes; maximum
segments is a count. Observed values use exact decimal strings. An observed
zero is not a missing value, and each unreadable label has its own status.
These are separate sysfs reads, not a benchmark; the command neither opens the
block device nor changes queue configuration.

For an offline handoff, use `scripts/plan_hub_block_transfer_limits.py` with the
explicit disk name, the saved capabilities and report, and independently
recorded SHA-256 digests for both. This checks the schema and units without
sampling the host or authorizing deployment.

### Block queue policy labels

`eld-engine storage block-queue-policy --device nvme0n1` reads the Linux
filesystem read-ahead setting in bytes, the kernel request allocation limit
as a count, and the request completion affinity policy for one whole disk.
The request count is not a measurement of in-flight I/O or hardware queue
depth; it applies to a read or write allocation pool and may apply per block
cgroup. The completion policy is not a measurement of where requests
actually completed. This command reads sysfs only and never tunes the disk.

For an offline queue policy handoff, use
`scripts/plan_hub_block_queue_policy.py` with one selected disk name and the
independently recorded SHA-256 digest of each saved capabilities and report
file. Verification does not read the host or apply a policy.
