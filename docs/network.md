# Network link diagnostics and lab tests

## Passive network link health

Run `eld-engine network health --interface eth0` with the name of the interface
to inspect. The JSON snapshot shows carrier, negotiated speed when available,
duplex, Linux operational state, traffic and error/drop counters, and carrier
changes. Receive CRC errors and receive-buffer misses are reported separately
when available. These counters can help distinguish frame errors from receive
pressure, but do not identify the root cause. Linux can report an explicit
`unknown` operational state even when the attribute is readable. The command
reads only that interface's Linux sysfs observations and sends no traffic.
Counters are cumulative, read separately, and are not a bandwidth or
packet-loss test. See the kernel's [interface statistics](https://docs.kernel.org/networking/statistics.html)
and [operational states](https://docs.kernel.org/networking/operstates.html).

Add `--sample-ms 1000` to take two passive snapshots (allowed: 1–60,000 ms).
The report records the monotonic interval and whether the same boot and
interface identity were observed. The statistics directory must also stay the
same across the samples. It reports per-counter differences only with
comparable observations, and withholds all differences if a counter decreases.
Consult `delta.counter_coverage` and `delta.comparable_counters` before interpreting
the results: `none` means no readable counter pair, not measured zeros;
`partial` and `complete` indicate how many of the nine pairs were readable.
Unchanged endpoint carrier states may still hide transitions recorded by
`carrier_changes`. Sysfs fields are read sequentially; the result is not a
precise rate, loss percentage, or proof that no transient reset occurred.
Boot identifiers are not printed.

## Carrier transitions for one interface

```sh
eld-engine network carrier-directions --interface eth0
```

This passive command reads Linux's `carrier_up_count` and `carrier_down_count`
for one explicitly selected interface. It verifies the interface registration
around the reads. Each value is a decimal string when observed, so an observed
`"0"` is distinct from a missing or unreadable counter. An unavailable or changed
interface registration yields no counter values.

The counters are separate sysfs reads, not an atomic pair. They report kernel
carrier transitions for the current interface registration, not throughput,
packet loss, or the cause of a link flap. This command does not send traffic,
reconfigure interfaces, or compute changes between invocations.

To check a saved report without touching the board, provide the interface and
the SHA-256 from its trusted capture record:

```sh
python3 scripts/check_network_carrier_directions.py --report carrier.json \
  --interface eth0 --expected-sha256 "$EXPECTED_SHA256"
```

The offline checker verifies the saved bytes and report structure. It does not
resample the interface, measure counter changes, or establish current link health.

## Configured interface limits

Use a build whose help lists this command. The published v0.4.0 Linux x86-64
asset does not expose it. The offline tools require a saved report from a
build that supports this evidence format.

```sh
eld-engine network interface-limits --interface eth0
```

The command reads the configured interface MTU in bytes and the transmit queue
length in packets from Linux sysfs, using separate reads within one observed
interface registration. An observed zero queue length is not the same as an
unavailable reading. It does not measure path MTU, link throughput, current
queue occupancy, or the hardware ring size, and never changes the settings.

To validate saved JSON off-device, run
`python3 scripts/check_network_interface_limits.py --report limits.json --interface eth0 --expected-sha256 DIGEST`.
Use the expected digest and interface from the capture record. This verifies
file integrity and report format, not device identity or current configuration.

To compare two independently selected reports, use their recorded digests:

```sh
python3 -B scripts/compare_network_interface_limits.py \
  --before before.json --expected-before-sha256 "$BEFORE_SHA256" \
  --after after.json --expected-after-sha256 "$AFTER_SHA256" --interface eth0
```

The comparison reports changes only where both values were observed. Missing or
withheld values are not comparable, including when the other report shows zero.
A shared interface name does not establish that both captures came from the
same device or interface registration. Capture order is supplied by the caller.

## Interface name and address assignment

```sh
eld-engine network interface-assignment --interface eth0
```

This read-only command reports how Linux assigned the selected interface name
and hardware address, without reading or returning the actual address. It
uses separate sysfs reads within one observed interface registration. A
kernel-reported permanent assignment is a label, not proof of device identity
or firmware provenance. Missing fields remain unavailable, and unrecognized
codes are invalid rather than guessed. It does not open a socket or modify the
interface.

To verify saved JSON off-device, use
`python3 scripts/check_network_interface_assignment.py --report assignment.json --interface eth0 --expected-sha256 DIGEST`.
Supply the expected SHA-256 and interface independently. The checker validates
the exact report format and known labels; it rejects unexpected fields, including
a hardware address, and does not authenticate the device or resample it.

## Operational link state for one interface

```sh
eld-engine network link-state --interface eth0
```

Compare carrier, the driver's dormant/testing flags, the configured link mode,
and the kernel operational state. Values are sampled separately, not as one
atomic snapshot. Carrier can be present while the interface remains dormant.
A missing attribute is not false, and an operational state of `unknown` is an
observed kernel value, not a successful connectivity check. The command does not
read addresses, change link settings, start self-tests, or send packets.
See the [Linux operational-state guide](https://www.kernel.org/doc/html/v6.8/networking/operstates.html).

For saved evidence, independently select the interface and expected SHA-256:

```sh
python3 scripts/check_network_link_state.py --interface eth0 \
  --report link-state.json --expected-sha256 "$EXPECTED_SHA256"
```

The checker reads only the saved file. It rejects changed bytes and unexpected
fields, keeps missing driver flags distinct from observed false, and does not
infer connectivity from any reported state.

## Driver binding for one interface

`eld-engine network driver --interface eth0` reads only the selected
interface's backing device and driver/module symlinks. It supports the
PCI, platform, USB, virtio, auxiliary and SDIO bus link layouts. A virtual
interface may have no backing device link, an observed device may be
unbound, and a binding can exist without an exposed module link. This is a
point-in-time kernel observation, not firmware data or proof of health.
The command does not open a socket or modify the interface.

To validate a saved JSON result off-device, use
`python3 scripts/check_network_driver_binding.py --report driver.json --interface eth0 --expected-sha256 DIGEST`.
Supply the expected digest from the capture record. This checks schema, interface
and file integrity; it does not prove device identity or capture time.

## PCI device for one interface

Run `eld-engine network pci-device --interface eth0` to match one network
interface to its backing PCI function. When status is `observed`, use the
returned `pci_bdf` with `eld-engine pcie locality --device BDF`, or with
`eld-engine pcie link --device BDF` when that device exposes link attributes.
If no PCI function is reported, stop rather than guess. Loopback, non-PCI
devices, missing devices and inconsistent aliases are distinct states.
No traffic is sent and no network addresses are collected. A successful
mapping does not imply speed, width, or hardware health.

## Read one NIC driver and firmware label

`eld-engine network driver-info --interface eth0` reads driver, version,
optional firmware label and a canonical PCI address from Linux
[ETHTOOL_GDRVINFO](https://github.com/torvalds/linux/blob/master/include/uapi/linux/ethtool.h).
The live query currently supports little-endian Linux x86-64 and AArch64
using glibc or musl. Other builds report unsupported. The network interface
index is checked on both sides of the query; it is not proof of continuous
hardware identity. No packets are sent and no configuration is changed.
The firmware label is driver-reported metadata, not a firmware integrity check.

Verify a saved live report without querying the interface using
`python3 scripts/check_network_driver_live.py --report driver.json --interface eth0 --expected-sha256 SHA256`.
Use the independently selected interface and digest.

With verified saved capabilities, add `--network-driver-interface eth0`
to `scripts/plan_board_bringup.py` for a read-only command preview.
An unsupported ABI produces no command; nothing runs or joins the default batch.

## Offline driver and firmware labels

`eld-engine network driver-info-decode < captured-driver-info.bin` accepts one
saved 196-byte little-endian Linux `ETHTOOL_GDRVINFO` result. It does not perform
the IOCTL, access an interface, or transmit traffic. Driver, driver version and
firmware labels are distinct, and firmware is an optional driver-provided label.
The decoder only returns a canonical PCI BDF as the bus label and does not echo
other raw bus identifiers. It cannot verify where or when a capture was acquired.
Retain that provenance separately; do not share raw captures by default.
[Linux ethtool UAPI](https://github.com/torvalds/linux/blob/master/include/uapi/linux/ethtool.h)

## Queue topology

`eld-engine network queues --interface eth0` reports the RX and TX queue
IDs that Linux currently exposes for the selected interface. It scans up to
1,024 directory entries per read and withholds results if the interface or
visible queue list changes. It does not read queue tuning settings, change
configuration, or send traffic. These are kernel-visible queues, not a
measurement of NIC capacity, descriptor rings, traffic balance or throughput.

To group saved queue and PCI mapping evidence on the controller, invoke
`scripts/summarize_network_topology.py` with the selected interface and
both capture digests. Pass `--binding driver.json --binding-sha256 DIGEST`
to include the separately saved driver binding. The three reports share
a checked interface label; they do not prove the device stayed attached or
that the reports came from the same instant.

## TCP loopback

```sh
./target/release/eld-engine network --size-mib 8 --timeout-ms 5000
```

The command connects two TCP sockets through a listener bound to `127.0.0.1` on an ephemeral port. Timing starts after connection setup and covers one-way application throughput, including receiving and verifying the payload. The result covers the local TCP stack. Physical NIC throughput requires a separate measurement. The command uses the system's existing loopback configuration. `--size-mib` accepts 1–64 and defaults to 8. `--timeout-ms` accepts 1–30000 and defaults to 5000.

## TCP peer throughput and round-trip latency

Run these commands on two machines on an isolated wired or Wi-Fi test network. Use the numeric IPv4 address assigned to the intended interface on each machine. Agree on the port, session value, payload size, and probe count. The example uses addresses in a private subnet.

```sh
# Receiver
./target/release/eld-engine network peer-server --bind 192.168.5.10 \
  --peer 192.168.5.11 --port 5555 --session 0123456789abcdef0123456789abcdef
# Sender
./target/release/eld-engine network peer-client --bind 192.168.5.11 \
  --peer 192.168.5.10 --port 5555 --session 0123456789abcdef0123456789abcdef
```

The receiver accepts one connection from the named peer. The sender binds its source address. Both processes check the matching 32-hex-character session and budgets. The session identifies a test and provides no cryptographic protection. Public addresses, names, wildcard addresses, multicast, and addresses ending in `.0` or `.255` are refused. The receiver can use `--port 0` to print a kernel-assigned port for a local fixture.

`--size-mib` accepts 1–64 (default 8), `--pings` accepts 1–1000 (default 20), and `--timeout-ms` accepts 1–30000 (default 30000). The deadline includes connection setup or waiting for the sender. Latency is the application's TCP echo round trip. The receiver then verifies a one-way payload and reports throughput. The sender times the transfer through the final acknowledgment. Swap roles for the reverse path. Linux routing and the selected addresses determine the actual path. The command does not identify the physical link or measure wire-level latency.

A peer fixture using two distinct loopback addresses passed natively and with the OpenWrt 25.12.6 AArch64 APK and 24.10.8 MIPS little-endian IPK binaries under QEMU user mode. The same test passed with Jetson Linux 39.2.2 SDK and sample libraries. Hardware Ethernet and Wi-Fi measurements remain unverified.

### Preview a dedicated link run

The host-side planner emits argument arrays and planned byte and latency
probe counts. It does not run commands, discover hosts or set up routes.

```sh
python3 scripts/plan_network_peer.py \
  --sender eth1 172.31.95.1/30 --receiver enP1p1s0 172.31.95.2/30 \
  --port 5555 --session "$(openssl rand -hex 16)"
```

Use independently verified addresses and confirm on both endpoints that the
route uses the dedicated interface and source address, without a gateway
or console tunnel in the measurement path. Start the receiver before the
sender, save ingress/egress health on both sides, and retain the two
process results. A preview does not prove routing, permission, or a
physical measurement. Treat unsolicited traffic and a missing or mismatched
peer as invalid runs, not as performance results.

### Correlate sender and receiver results

Add `--peer-receipt` to both peer commands and separately save each stdout
and exit status. The additional success record binds the session label,
mirrored addresses, listener port, verified byte count and probe count. It
does not replace the process exit status or the normal human output.

```sh
python3 scripts/check_network_peer_evidence.py \
  --sender-output sender.txt --receiver-output receiver.txt \
  --sender-ip 192.168.5.11 --receiver-ip 192.168.5.10 --port 5555 \
  --session "$SESSION" --size-mib 8 --probes 20 \
  --sender-exit "$SENDER_STATUS" --receiver-exit "$RECEIVER_STATUS"
```

Supply the expected parameters and exit statuses from trusted executions,
not inferred from the evidence files. Correlation does not authenticate a
remote endpoint, establish a physical path, or certify link health.

### Check route lookups separately from TCP receipts

On each trusted endpoint, save the IPv4 route lookup for the intended source
and peer, for example `ip -j -4 route get "$PEER_IP" from "$LOCAL_IP"`.
Compare both files with `scripts/check_peer_route_evidence.py --help`.
A local route (including one that names the expected interface), a gateway,
or an unexpected interface cannot qualify a direct-link test. Exit 0 means
the lookups match, 2 means the lookups describe a local or different path,
and 1 means the evidence could not be read or validated.

A lookup is a point-in-time kernel decision, not a trace of the test socket
or proof that a cable was used. A veth result is virtual, not physical.
For hardware qualification retain trusted endpoint identities, interface
and negotiated-link evidence, and observations made during the same isolated
run. Do not use the management SSH tunnel as the measured link.

To check a saved window from a build that reports counter coverage, run
`python3 scripts/check_network_health_window.py --evidence nic.json --interface eth0 --sample-ms 1000`
on the controller, using the same independently chosen interface and interval
as the original run. It checks the exact counter arithmetic, coverage, and
reset/withhold behavior against the two snapshots and returns their evidence
hash. It does not run a command on the target or prove the report came from
the claimed device, that a reset did not occur between samples, or that the
interface identity claim is authentic.

The controller's passive-evidence verifier uses the same arithmetic for nested
NIC windows. Older saved windows without coverage fields are accepted only
when their original counter values and withheld/reset states are consistent.
Matching saved JSON and stdout by themselves cannot establish valid arithmetic.

### Passive local RDMA port

If you already know the local RDMA device and port, pass both explicitly:

```sh
eld-engine fabric rdma-port --device mlx5_0 --port 1
```

The command reads only `state`, `phys_state`, `link_layer`, and `rate` on
that selected sysfs port. It does not enumerate other ports, read GIDs or
hardware counters, change settings, or start traffic. The outer status
describes the selected port; each attribute separately reports availability.
The link rate is a kernel-reported RDMA value, not measured throughput or
an independent Ethernet line-rate reading. Software and hardware RDMA are
not distinguished. Check `capabilities` for `contracts.passive_rdma_port`
before invoking the command from another app.

For a saved report from that command, the host-side checker verifies the
selected device and port and can compare the exact bytes to a known digest:

```sh
python3 -B scripts/check_passive_rdma_report.py --report rdma.json --device mlx5_0 --port 1
```

An independently saved four-field capture can be compared by adding
`--capture saved-attrs.json --capture-sha256 "$CAPTURE_SHA256"` and supplying
`--expected-sha256 "$REPORT_SHA256"` for the report. The comparison marks
each raw value as matching, different, or not comparable when either
observation is missing. The capture itself carries no device or port
attribution. Matching values do not certify the device, physical link or report origin.

### Offline RDMA port observations

The host-side checker can decode a saved JSON fixture with exactly the Linux
`state`, `phys_state`, `link_layer`, and `rate` attribute strings for one
RDMA port (use JSON null for unavailable). For example:

```json
{"state":"4: ACTIVE","phys_state":"5: LinkUp","link_layer":"InfiniBand","rate":"400 Gb/sec (4X NDR)"}
```

```sh
python3 -B scripts/check_rdma_port_capture.py --capture /path/to/saved-fixture.json
```

An optional `--expected-sha256` compares the exact saved bytes with an
independently known digest. It does not authenticate the hardware.
This never probes a device, starts traffic, or verifies which device supplied
the data. The displayed link rate is a kernel report, not throughput.
Ethernet alone doesn't prove a usable RoCE path. For example, Linux software
RoCE (RXE) can report an active Ethernet port with a kernel-reported RDMA
rate of `2.5 Gb/sec (1X SDR)` when the Ethernet link speed is unknown.
This is neither a measured Ethernet line rate nor proof of a hardware adapter.
[RXE port query](https://github.com/torvalds/linux/blob/v6.12/drivers/infiniband/sw/rxe/rxe_verbs.c)
· [Linux Ethernet speed mapping](https://github.com/torvalds/linux/blob/v6.12/drivers/infiniband/core/verbs.c). No GID or network address
is captured, and no fabric or hardware qualification is implied.
[Linux RDMA sysfs ABI](https://www.kernel.org/doc/html/v6.10/admin-guide/abi-stable.html#abi-file-stable-sysfs-class-infiniband)

## Selected queue steering

`eld-engine network queue-steering --interface eth0 --queue rx-0` reads the
selected RX queue's RPS CPU mask. Use `--queue tx-0` to read the selected
TX queue's XPS CPU and RX queue masks. These are configured index sets,
not observed packet placement, throughput, or IRQ routing. An empty set
is a reported zero mask. A missing attribute is `unavailable`. No setting
is changed. Use the interface and queue confirmed on your device.

```sh
eld-engine network queue-steering --interface eth0 --queue tx-0 > steering.json
python3 scripts/check_network_queue_steering.py --report steering.json \
  --interface eth0 --queue tx-0 --expected-sha256 '<independently recorded SHA-256>'
```

[Linux network queue sysfs ABI](https://docs.kernel.org/admin-guide/abi-testing-files.html#abi-file-testing-sysfs-class-net-queues)

The offline Hub bring-up preview takes both `--steering-interface eth0` and
`--steering-queue tx-0` with a matching captured capability. It prints a read-only
proposal, does not auto-select a device or queue, and does not execute it.
