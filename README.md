<div align="center">

# Embedded Linux Diagnostic Engine

[![CI](https://github.com/brucerry/embedded-linux-diagnostic-engine/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/brucerry/embedded-linux-diagnostic-engine/actions/workflows/ci.yml?query=branch%3Amain)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Hardware benchmarks and diagnostics for Linux boards and servers, in a dependency-free Rust CLI.

</div>

---

## Run on a board

Pick the verified [release binary](https://github.com/brucerry/embedded-linux-diagnostic-engine/releases) that matches the **board's CPU and C library**, or build it with the board's SDK. Match its SHA-256 against the release checksums before copying it. On the board, name the executable `eld-engine`:

```sh
chmod +x ./eld-engine
./eld-engine --help
./eld-engine capabilities
./eld-engine inventory
```

The examples below use `eld-engine` on PATH. Use `./eld-engine` if you copied it into the current directory. Replace example IDs and paths with those on your board. A command can be built in even when the board lacks the device, driver, kernel interface, or permission it needs.

---

## On-board diagnostic commands

### Passive inspection

These commands do not generate test traffic or write to the selected device.

| Component | Built-in command | What it checks |
| --- | --- | --- |
| [Linux power supply state](docs/power.md#inspect-one-linux-power-supply) | `eld-engine inventory power-supply --supply AC` | Selected class type, online code and presence where exposed; no power or health test |
| [Local IPMI registration](docs/bmc.md#check-for-local-linux-ipmi-registrations) | `eld-engine inventory ipmi` | Read-only Linux class labels; no BMC query or health check |
| [GPU or accelerator](docs/gpu.md) | `eld-engine accelerator inventory`<br>`eld-engine accelerator interfaces`<br>`eld-engine pcie health --device 0000:65:00.0 --sample-ms 1000` | Enumerated device, driver, registered interfaces, PCIe link, and available error counters; not a compute test |
| [AMD GPU sensors](docs/gpu.md#amd-gpu-sensors) | `eld-engine accelerator amdgpu-hwmon --device 0000:65:00.0` | Temperature and supported power channels on the selected AMDGPU-bound device |
| [Jetson power rails](docs/power.md#selected-ina3221-power-rail-readings) | `eld-engine power ina3221 --node 1-0040` | Voltage and current on the selected rail monitor, not necessarily GPU-only |
| [NIC driver and firmware](docs/network.md#read-one-nic-driver-and-firmware-label) | `eld-engine network driver-info --interface eth0` | Read-only driver and firmware labels; no traffic or firmware verification |
| [Linux powercap](docs/power.md#read-saved-linux-powercap-inventory) | `eld-engine inventory` | Kernel-reported zone counters and optional power readings; not a health verdict |
| [Board, CPU, memory, thermal](docs/system.md#read-host-resource-inventory) | `eld-engine inventory` | Board and kernel metadata, resources, and available thermal and error counters |
| [Thermal sampling window](docs/system.md#inspect-one-saved-thermal-zone) | `eld-engine inventory --thermal-sample-ms 240` | Two passive temperature observations and comparable changes; no cooling load test |
| [Thermal trip point](docs/system.md#read-one-thermal-trip-point) | `eld-engine thermal trip --zone thermal_zone0 --trip 0` | One selected kernel threshold and hysteresis; no thermal policy writes or trip activation |
| [hwmon temperature](docs/system.md#read-one-hwmon-temperature-channel) | `eld-engine hwmon temperature --sensor hwmon0 --channel 1` | One selected raw temperature-channel reading, without assuming units |
| [hwmon voltage](docs/power.md#read-one-hwmon-voltage-channel) | `eld-engine hwmon voltage --sensor hwmon0 --channel 0` | Kernel-reported millivolts from one selected channel |
| [hwmon instantaneous power](docs/power.md#read-one-hwmon-power-channel) | `eld-engine hwmon power --sensor hwmon0 --channel 1` | Kernel-reported microwatts from one selected channel |
| [hwmon fan speed](docs/system.md#read-one-hwmon-fan-channel) | `eld-engine hwmon fan --sensor hwmon0 --channel 1` | RPM from one selected tachometer channel |
| [Memory scrub rate (EDAC)](docs/system.md#selected-edac-memory-scrub-rate) | `eld-engine ram edac-scrub-rate --controller mc0` | Read the selected legacy controller rate in bytes/s; no scrub command or change |
| [Memory controller errors (EDAC)](docs/system.md#selected-memory-controller-error-trends) | `eld-engine ram edac --controller mc0` | Read one selected controller’s Linux counters; absent data is unavailable, not zero errors |
| [Thermal cooling state](docs/system.md#read-one-thermal-cooling-device) | `eld-engine thermal cooling --device cooling_device0` | Current and maximum cooling state on one selected device |
| [CPU thermal throttle events](docs/system.md#read-cpu-thermal-throttle-events) | `eld-engine thermal throttle --cpu 0` | Selected logical CPU’s core and package event counters where exposed |
| [CPU availability](docs/system.md#read-kernel-cpu-availability) | `eld-engine cpu availability` | Kernel online, offline, present, and possible logical CPU lists |
| [CPU topology labels](docs/system.md#read-topology-labels-for-one-logical-cpu) | `eld-engine cpu topology --cpu 0` | Kernel package, die, core and thread-sibling labels for one logical CPU |
| [CPU scheduler capacity](docs/system.md#read-scheduler-capacity-for-one-logical-cpu) | `eld-engine cpu capacity --cpu 0` | Kernel scheduler scale for one logical CPU, if exposed |
| [CPU idle driver and governor](docs/system.md#read-cpu-idle-driver-and-governor) | `eld-engine cpu idle-driver` | Kernel CPUIdle driver and active governor labels only |
| [CPU SMT snapshot](docs/system.md#read-the-linux-smt-snapshot) | `eld-engine cpu smt` | Read-only kernel SMT activity and control-policy labels |
| [CPU self-placement](docs/system.md#read-the-calling-threads-placement) | `eld-engine cpu self-placement` | Read the CPU and memory-node allowances inherited by this Engine thread |
| [CPU idle accounting](docs/system.md#read-one-cpu-idle-accounting-snapshot) | `eld-engine cpu idle-accounting --cpu 0 --state 2` | Linux CPUIdle usage, time and rejected counters for one state |
| [CPU idle-state descriptor](docs/system.md#read-one-cpu-idle-state-descriptor) | `eld-engine cpu idle-state --cpu 0 --state 2` | Kernel state label, declared exit latency and target residency, and per-CPU disable flag |
| [CPU cache entry](docs/system.md#read-one-cpu-cache-entry) | `eld-engine cpu cache --cpu 0 --index 0` | Kernel cache type, capacity, line size and sharing labels |
| [CPU frequency policy](docs/system.md#read-one-cpu-frequency-policy) | `eld-engine cpufreq policy --policy policy0` | Policy limits and separate driver and hardware readings where exposed |
| [CPU frequency residency](docs/system.md#read-cpu-frequency-residency) | `eld-engine cpufreq stats --policy policy0` | Kernel counters for time at each frequency and frequency transitions where exposed |
| [Kernel module labels](docs/system.md#read-one-kernel-modules-labels) | `eld-engine kernel module --name xhci_pci` | Selected module version and source checksum, when the running kernel exposes them |
| [Kernel diagnostic flags](docs/system.md#read-the-running-kernel-taint-flags) | `eld-engine kernel taint` | Current kernel taint mask and bit positions, not a root-cause or health verdict |
| [CPU, memory, I/O pressure](docs/system.md#passive-linux-pressure-snapshot) | `eld-engine pressure` | Linux PSI where available |
| [HugeTLB pool](docs/system.md#read-a-selected-hugetlb-pool) | `eld-engine memory hugepages --size-kib 2048` | Counts for one selected Linux huge-page size |
| [Transparent Huge Pages policy](docs/system.md#read-the-global-thp-policy) | `eld-engine memory thp-policy` | Selected global Linux THP enable and defrag settings |
| [Firmware labels](docs/system.md#read-dmi-firmware-labels) | `eld-engine board firmware` | Read only the BIOS vendor, version, and date labels Linux exposes through DMI |
| [Kernel clocksource](docs/system.md#read-the-linux-clocksource) | `eld-engine kernel clocksource` | Read Linux timekeeping source labels; does not change the active clocksource |
| [Boot uptime](docs/system.md#read-kernel-uptime) | `eld-engine boot uptime` | Elapsed uptime from the current procfs view, without wall-clock or boot-identity claims |
| [Memory and swap capacity](docs/system.md#read-memory-and-swap-capacity) | `eld-engine memory capacity` | RAM headroom, swap capacity and optional zswap gauges from one kernel read |
| [VM reclaim and swap counters](docs/system.md#read-vm-reclaim-and-swap-counters) | `eld-engine memory vmstat` | System-wide swap, reclaim, major-fault, and OOM event counters where exposed |
| [Expected PCIe device](docs/pcie.md#check-expected-pci-devices) | `eld-engine inventory --require-pcie 0000:01:00.0=14c3:7990` | Whether the expected vendor/device is at that PCI address |
| [PCIe locality](docs/pcie.md#selected-pcie-function-locality) | `eld-engine pcie locality --device 0000:01:00.0` | Kernel-reported NUMA node and local CPU hints for one function |
| [PCIe SR-IOV counts](docs/pcie.md#inspect-sr-iov-counts-on-a-selected-pci-function) | `eld-engine pcie sriov --device 0000:01:00.0` | Kernel VF limit and enabled VF count; read-only, with absent values reported separately |
| [PCI D3cold policy](docs/pcie.md#read-the-pci-d3cold-policy-bit) | `eld-engine pcie d3cold-policy --device 0000:01:00.0` | Read-only policy bit, not current power state |
| [PCI power state](docs/pcie.md#read-the-kernel-reported-pci-power-state) | `eld-engine pcie power-state --device 0000:01:00.0` | Reads the selected function’s kernel-reported D-state; does not measure power |
| [PCIe runtime power management](docs/pcie.md#inspect-pci-runtime-power-management) | `eld-engine pcie runtime-pm --device 0000:01:00.0` | Kernel runtime-PM state and active/suspended time, read-only |
| [PCIe IRQs](docs/pcie.md#selected-pci-function-irqs) | `eld-engine pcie irqs --device 0000:01:00.0` | Kernel IRQ label and allocated MSI/MSI-X vectors for one function |
| [PCIe IOMMU membership](docs/pcie.md#selected-pci-iommu-membership) | `eld-engine pcie iommu --device 0000:01:00.0` | Read the selected PCI function’s kernel group and PCI peers |
| [Ethernet or Wi-Fi interface](docs/network.md#passive-network-link-health) | `eld-engine network health --interface eth0 --sample-ms 1000` | Link state and comparable error/drop counter changes, not throughput |
| [Network carrier transitions](docs/network.md#carrier-transitions-for-one-interface) | `eld-engine network carrier-directions --interface eth0` | Read kernel link-up and link-down counters separately, without sending traffic |
| [Interface limits](docs/network.md#configured-interface-limits) | `eld-engine network interface-limits --interface eth0` | Read configured MTU and transmit queue length; no traffic or configuration change |
| Operational link state | `eld-engine network link-state --interface eth0` | [Networking diagnostics](docs/network.md#operational-link-state-for-one-interface) |
| Interface name/address assignment | `eld-engine network interface-assignment --interface eth0` | [Networking diagnostics](docs/network.md#interface-name-and-address-assignment) |
| [Network queues](docs/network.md#queue-topology) | `eld-engine network queues --interface eth0` | RX and TX queue IDs exposed by Linux, without sending traffic |
| [Network queue steering](docs/network.md#selected-queue-steering) | `eld-engine network queue-steering --interface eth0 --queue tx-0` | Read configured RPS or XPS masks for one selected queue |
| [NIC driver binding](docs/network.md#driver-binding-for-one-interface) | `eld-engine network driver --interface eth0` | Backing bus and active Linux driver or module for one interface, without sending traffic |
| [NIC PCI device](docs/network.md#pci-device-for-one-interface) | `eld-engine network pci-device --interface eth0` | Backing PCI address for one NIC, for related PCIe diagnostics |
| [Saved NIC driver information](docs/network.md#offline-driver-and-firmware-labels) | `eld-engine network driver-info-decode < captured-driver-info.bin` | Driver and optional firmware labels from a saved capture only |
| [RDMA port](docs/network.md#passive-local-rdma-port) | `eld-engine fabric rdma-port --device mlx5_0 --port 1` | Selected local port state and kernel-reported rate, not measured throughput |
| [NVMe controller](docs/storage.md#passive-nvme-controller-status) | `eld-engine storage nvme-health --controller nvme0` | Controller state, transport, model, and firmware; not a live SMART read |
| [Block queue profile](docs/storage.md#passive-block-queue-profile) | `eld-engine storage block-queue --device nvme0n1` | Logical/physical block sizes, I/O alignment hints and reported rotational flag |
| [Block queue cache labels](docs/storage.md#passive-block-queue-cache-labels) | `eld-engine storage block-cache --device nvme0n1` | Reads kernel write-cache policy and Force Unit Access support labels without opening the device |
| [Block discard limits](docs/storage.md#passive-block-discard-limits) | `eld-engine storage block-discard-limits --device nvme0n1` | Read discard granularity and hardware/configured queue limits; never issue a discard |
| [Zoned block queue labels](docs/storage.md#passive-zoned-block-queue-labels) | `eld-engine storage block-zoned --device nvme0n1` | Read the zone model, count and configured queue limits; never issue a zone command |
| [Block I/O scheduler label](docs/storage.md#passive-block-io-scheduler) | `eld-engine storage block-scheduler --device nvme0n1` | Read the current and advertised scheduler names without changing settings |
| [Block I/O counters](docs/storage.md#passive-block-io-counters) | `eld-engine storage block-stats --device nvme0n1` | Kernel statistics for one selected block device; no I/O workload |
| [SATA link](docs/storage.md#passive-sata-link-speed) | `eld-engine storage sata-link --link link1` | Negotiated speed and driver/hardware limits when Linux exposes them; not disk throughput |
| [eMMC](docs/storage.md#passive-mmc-wear-observations) | `eld-engine storage mmc-health --card mmc0:0001` | Cached wear indicators when the driver exposes them; not SD card support |
| [HDMI output](docs/display.md#hdmi-connector-observations-and-capture-delivery) | `eld-engine hdmi status --connector card0-HDMI-A-1`<br>`eld-engine hdmi connector --connector card0-HDMI-A-1` | Connection and advertised modes, including JSON for controllers. No active signal timing. |

### Active tests on a lab board

Use dedicated fixtures for bus tests. Don't run them against an in-use device, console, or production link. See the [peripheral fixture guide](docs/peripherals.md) for wiring, prerequisites, and limits.

| Component | Built-in command | Prerequisite |
| --- | --- | --- |
| [CPU / RAM](docs/system.md#cpu-and-ram) | `eld-engine cpu --duration-ms 500` / `eld-engine ram --duration-ms 500 --buffer-kib 1024` | Brief local load |
| [IRQ affinity](docs/system.md#selected-irq-affinity) | `eld-engine irq affinity --irq 42` | Read-only CPU routing lists for one IRQ |
| [IRQ counts](docs/system.md#selected-irq-counts) | `eld-engine irq counts --irq 42` | Cumulative Linux interrupt counts for one IRQ, by CPU |
| [Storage](docs/storage.md#storage) | `eld-engine storage --dir /tmp --size-mib 4` | Writable scratch space with 4 MiB free; use a mounted test volume to measure storage rather than RAM-backed `/tmp` |
| [TCP](docs/network.md#tcp-loopback) | `eld-engine network --size-mib 4` | Local loopback only; [peer mode](docs/network.md#tcp-peer-throughput-and-round-trip-latency) for a separate lab link |
| [UART](docs/peripherals.md#uart-loopback) | `eld-engine uart --device /dev/ttyUSB0 --loopback` | Dedicated serial loopback, not a console |
| [I²C adapter label](docs/peripherals.md#read-one-i2c-adapter-label) | `eld-engine i2c adapter --bus 0` | Registered logical adapter metadata only, no traffic |
| [I²C](docs/peripherals.md#i2c-fixture-read-latency) | `eld-engine i2c --adapter /dev/i2c-1 --address 0x48 --fixture --read-bytes 2` | Isolated fixture that supports those reads |
| [SPI](docs/peripherals.md#spi-fixture-throughput) | `eld-engine spi --device /dev/spidev0.0 --loopback` | Dedicated MOSI↔MISO loopback |
| [GPIO input](docs/peripherals.md#gpio-input-read-latency-chardev-v2) | `eld-engine gpio --chip /dev/gpiochip0 --offset 7 --input-fixture` | Spare input using the GPIO v2 ABI |
| [IIO humidity and temperature](docs/peripherals.md#iio-humidity-and-temperature) | `eld-engine iio humidity-temperature --device iio:device0` | Existing Linux `hdc2010` IIO driver; two separate channel reads |
| [HDC2010-family capture decode](docs/peripherals.md#offline-hdc2010-capture-decoding) | `eld-engine i2c hdc2010-decode --capture-hex HEX26` | Saved capture only; no bus access |
| [IIO input](docs/peripherals.md#iio-raw-input-cadence) | `eld-engine iio --device iio:device0 --channel in_voltage0 --samples 100` | Known sensor channel safe for repeated reads |
| [USB link speed](docs/peripherals.md#read-one-usb-link-speed) | `eld-engine usb link --device 1-3.2` | Kernel-reported speed of one selected USB device, not throughput |
| [USB](docs/peripherals.md#usb-bulk-loopback) | `eld-engine usb --device /dev/bus/usb/001/011 --interface 0 --out-endpoint 0x01 --in-endpoint 0x81 --loopback` | Dedicated bulk echo fixture with matching endpoints |
| [CAN / CAN FD](docs/peripherals.md#classic-can-and-can-fd-peer-fixture) | `eld-engine can receive --interface can0 --tx-id 0x124 --rx-id 0x123 --session 1234abcd --fixture` | Isolated two-node bus; start the receiver, then use the [matching sender](docs/peripherals.md#classic-can-and-can-fd-peer-fixture) |
| [Camera](docs/display.md#camera-delivery-rate) | `eld-engine camera --device /dev/video0 --frames 60` | Selected V4L2 capture device |
| [HDMI input capture](docs/display.md#hdmi-connector-observations-and-capture-delivery) | `eld-engine hdmi capture --device /dev/video0 --fixture --frames 60` | Dedicated HDMI capture source on V4L2 |
| [Stress](docs/stress.md#automatic-stress) | `eld-engine stress auto --test cpu --duration 5s` | Short CPU-only load; the default suite also runs RAM and TCP loopback |

---

## Build for a target

Build natively on the board or select the Rust target, linker, and standard library that match its SDK and C library. The crate sets none of those for you.

| Environment | Verification |
| --- | --- |
| Linux x86-64 | Native Debian builds and CLI tests |
| OpenWrt | Selected AArch64 SDKs from 21.02 through a pinned upstream revision, plus x86-64, Armv7, and both MIPS byte orders. Package and guest evidence varies by target. |
| NVIDIA Jetson Linux | AArch64 vendor SDK builds for 36.5.2 and 39.2.2, with CLI checks in matching userspaces under QEMU user mode |

Platform coverage varies by benchmark. Physical-board performance requires a run on the board and firmware you are evaluating.

---

## Guides

- [Diagnostic guides by component](docs/benchmarks.md) indexes all topic guides.
- [Validation and hardware coverage](docs/validation.md) records what was tested and where.
- [OpenWrt AArch64](docs/openwrt-compatibility.md) and [other OpenWrt architectures](docs/openwrt-platforms.md) cover SDK selection, packages, and guest checks.
- [Jetson Linux](docs/jetson-linux.md) covers NVIDIA SDK cross-builds and ABI checks.
- [Optional CUDA helper](docs/cuda.md) covers separate NVIDIA Toolkit builds and compute and transfer modes.
- [Optional ALSA helper](docs/audio.md) covers dedicated PCM loopback and software round-trip estimates.
- [Optional Jetson H.264 helper](docs/jetson-codec.md) covers separate hardware encode and decode fixtures.
