use crate::common::{Deadline, DEFAULT_DURATION_MS, MAX_DURATION_MS, MIB};
use crate::report::{identify, Subject};
use crate::{
    camera, can, cpu, gpio, gpio_chardev, hdmi, i2c, iio, network, network_peer, pcie, pcie_health,
    ram, spi, storage, stress, uart, usb,
};
use std::collections::HashMap;
use std::env;
use std::io::{self, Write};
use std::path::Path;
use std::time::Duration;

#[derive(Clone, Copy)]
enum Kind {
    Number(u64, u64),
    Path,
    Text,
    Flag,
    StressTest,
    StressDuration,
    I2cAddress,
}

use Kind::{Flag, Number};

const CPU_OPTIONS: &[(&str, Kind)] = &[("--duration-ms", Number(1, MAX_DURATION_MS))];
const RAM_OPTIONS: &[(&str, Kind)] = &[
    ("--duration-ms", Number(1, MAX_DURATION_MS)),
    (
        "--buffer-kib",
        Number(ram::MIN_BUFFER_KIB, ram::MAX_BUFFER_KIB),
    ),
];
const NVME_HEALTH_OPTIONS: &[(&str, Kind)] = &[("--controller", Kind::Text)];
const STORAGE_OPTIONS: &[(&str, Kind)] = &[
    ("--dir", Kind::Path),
    ("--size-mib", Number(1, storage::MAX_MIB)),
    ("--timeout-ms", Number(1, storage::MAX_TIMEOUT_MS)),
    ("--sync", Flag),
];
const NETWORK_HEALTH_OPTIONS: &[(&str, Kind)] = &[
    ("--interface", Kind::Text),
    (
        "--sample-ms",
        Number(1, crate::network_health::MAX_SAMPLE_MS),
    ),
];
const NETWORK_OPTIONS: &[(&str, Kind)] = &[
    ("--size-mib", Number(1, network::MAX_MIB)),
    ("--timeout-ms", Number(1, network::MAX_TIMEOUT_MS)),
];
const PEER_OPTIONS: &[(&str, Kind)] = &[
    ("--bind", Kind::Text),
    ("--peer", Kind::Text),
    ("--session", Kind::Text),
    ("--port", Number(0, u16::MAX as u64)),
    ("--size-mib", Number(1, network_peer::MAX_MIB)),
    ("--pings", Number(1, network_peer::MAX_PINGS)),
    ("--peer-receipt", Flag),
    ("--timeout-ms", Number(1, network_peer::MAX_TIMEOUT_MS)),
];
const CAN_OPTIONS: &[(&str, Kind)] = &[
    ("--interface", Kind::Text),
    ("--tx-id", Kind::Text),
    ("--rx-id", Kind::Text),
    ("--session", Kind::Text),
    ("--fixture", Flag),
    ("--fd", Flag),
    ("--frames", Number(1, can::MAX_FRAMES)),
    ("--timeout-ms", Number(1, can::MAX_TIMEOUT_MS)),
];
const CAMERA_OPTIONS: &[(&str, Kind)] = &[
    ("--device", Kind::Path),
    ("--frames", Number(2, camera::MAX_FRAMES)),
    ("--timeout-ms", Number(1, camera::MAX_TIMEOUT_MS)),
];
const HDMI_CAPTURE_OPTIONS: &[(&str, Kind)] = &[
    ("--device", Kind::Path),
    ("--fixture", Flag),
    ("--frames", Number(2, camera::MAX_FRAMES)),
    ("--timeout-ms", Number(1, camera::MAX_TIMEOUT_MS)),
];
const HDMI_STATUS_OPTIONS: &[(&str, Kind)] = &[("--connector", Kind::Text)];
const UART_OPTIONS: &[(&str, Kind)] = &[
    ("--device", Kind::Path),
    ("--loopback", Flag),
    ("--bytes", Number(1, uart::MAX_BYTES)),
    ("--timeout-ms", Number(1, uart::MAX_TIMEOUT_MS)),
];
const USB_OPTIONS: &[(&str, Kind)] = &[
    ("--device", Kind::Path),
    ("--interface", Number(0, 255)),
    ("--in-endpoint", Kind::Text),
    ("--out-endpoint", Kind::Text),
    ("--loopback", Flag),
    ("--bytes", Number(1, usb::MAX_BYTES)),
    ("--timeout-ms", Number(1, usb::MAX_TIMEOUT_MS)),
];
const IIO_OPTIONS: &[(&str, Kind)] = &[
    ("--device", Kind::Text),
    ("--channel", Kind::Text),
    ("--samples", Number(2, iio::MAX_SAMPLES)),
    ("--timeout-ms", Number(1, iio::MAX_TIMEOUT_MS)),
];
const HUGEPAGE_OPTIONS: &[(&str, Kind)] =
    &[("--size-kib", Number(1, crate::hugepage_pool::MAX_SIZE_KIB))];
const HWMON_CHANNEL_OPTIONS: &[(&str, Kind)] =
    &[("--sensor", Kind::Text), ("--channel", Number(1, 32))];
const INVENTORY_OPTIONS: &[(&str, Kind)] = &[
    ("--require-pcie", Kind::Text),
    ("--board-profile", Kind::Path),
    ("--thermal-sample-ms", Number(1, 60_000)),
    ("--evidence-json", Kind::Path),
];
const PCIE_LINK_OPTIONS: &[(&str, Kind)] = &[("--device", Kind::Text)];
const PCIE_HEALTH_OPTIONS: &[(&str, Kind)] = &[
    ("--device", Kind::Text),
    ("--save-snapshot", Flag),
    ("--sample-ms", Number(1, pcie_health::MAX_SAMPLE_MS)),
    ("--min-width", Number(1, 32)),
    ("--min-speed-gtps", Kind::Text),
];
const PCIE_THROUGHPUT_OPTIONS: &[(&str, Kind)] = &[("--device", Kind::Text), ("--fixture", Flag)];
const I2C_OPTIONS: &[(&str, Kind)] = &[
    ("--adapter", Kind::Path),
    ("--address", Kind::I2cAddress),
    ("--fixture", Flag),
    ("--read-bytes", Number(1, i2c::MAX_READ_BYTES)),
    ("--samples", Number(1, i2c::MAX_SAMPLES)),
    ("--timeout-ms", Number(1, i2c::MAX_TIMEOUT_MS)),
];
const SPI_OPTIONS: &[(&str, Kind)] = &[
    ("--device", Kind::Path),
    ("--loopback", Flag),
    ("--bytes", Number(1, spi::MAX_BYTES)),
    ("--timeout-ms", Number(1, spi::MAX_TIMEOUT_MS)),
];
const GPIO_OPTIONS: &[(&str, Kind)] = &[
    ("--pin", Number(0, u32::MAX as u64)),
    ("--chip", Kind::Path),
    ("--offset", Number(0, u32::MAX as u64)),
    ("--input-fixture", Flag),
    ("--samples", Number(1, gpio::MAX_SAMPLES)),
    ("--timeout-ms", Number(1, gpio::MAX_TIMEOUT_MS)),
];
const QUALIFICATION_PASSIVE_OPTIONS: &[(&str, Kind)] = &[
    ("--board-profile", Kind::Path),
    ("--require-pcie", Kind::Text),
    ("--network-interface", Kind::Text),
    ("--network-health-sample-ms", Kind::Number(1, 2000)),
    ("--thermal-sample-ms", Kind::Number(1, 2000)),
    ("--nvme-controller", Kind::Text),
    ("--mmc-card", Kind::Text),
    ("--edac-controller", Kind::Text),
    ("--include-system-health", Flag),
    ("--include-timeline", Flag),
    (
        "--pressure-series-samples",
        Number(2, crate::pressure::MAX_SAMPLES),
    ),
    (
        "--pressure-series-gap-ms",
        Number(
            crate::pressure::MIN_INTERVAL_MS,
            crate::pressure::MAX_INTERVAL_MS,
        ),
    ),
    ("--pcie-health-device", Kind::Text),
    ("--pcie-health-sample-ms", Number(1, 2000)),
    ("--evidence-json", Kind::Path),
    ("--run-id", Kind::Text),
];
const QUALIFICATION_PLAN_OPTIONS: &[(&str, Kind)] = &[
    ("--profile", Kind::Text),
    ("--include-local-load", Flag),
    ("--local-test", Kind::Text),
    ("--max-local-load-secs", Number(1, 14 * 24 * 3600)),
];
const STRESS_OPTIONS: &[(&str, Kind)] = &[
    ("--test", Kind::StressTest),
    ("--rounds", Number(1, stress::MAX_ROUNDS)),
    ("--duration-secs", Number(1, stress::MAX_DURATION_SECS)),
    ("--duration", Kind::StressDuration),
    ("--duration-ms", Number(1, stress::MAX_DURATION_MS)),
    (
        "--buffer-kib",
        Number(ram::MIN_BUFFER_KIB, ram::MAX_BUFFER_KIB),
    ),
    ("--network-mib", Number(1, network::MAX_MIB)),
    ("--timeout-ms", Number(1, stress::MAX_TIMEOUT_MS)),
    ("--storage-dir", Kind::Path),
    ("--storage-mib", Number(1, storage::MAX_MIB)),
    ("--storage-sync", Flag),
    ("--summary-json", Kind::Path),
    ("--events-ndjson", Kind::Path),
    ("--cancel-on-stdin-close", Flag),
    ("--run-id", Kind::Text),
];

enum Value<'a> {
    Number(u64),
    Path(&'a Path),
    Text(&'a str),
    Flag,
    StressTest(stress::Test),
}

struct Options<'a>(HashMap<&'a str, Value<'a>>);

impl<'a> Options<'a> {
    fn parse(command: &str, args: &'a [String], spec: &[(&str, Kind)]) -> Result<Self, String> {
        let mut values = HashMap::new();
        let mut args = args.iter();
        while let Some(option) = args.next() {
            let (_, kind) = spec
                .iter()
                .find(|(name, _)| *name == option.as_str())
                .ok_or_else(|| format!("unknown option '{option}' for {command}. See --help."))?;
            if values.contains_key(option.as_str()) {
                return Err(format!("option '{option}' may only be set once"));
            }
            if matches!(kind, Flag) {
                values.insert(option.as_str(), Value::Flag);
                continue;
            }
            let raw = args
                .next()
                .filter(|value| !value.starts_with("--"))
                .ok_or_else(|| format!("missing value for '{option}'"))?;
            let value = match kind {
                Number(min, max) => Value::Number(
                    raw.parse::<u64>()
                        .ok()
                        .filter(|value| (min..=max).contains(&value))
                        .ok_or_else(|| {
                            format!("'{option}' must be an integer between {min} and {max}")
                        })?,
                ),
                Kind::Path if raw.is_empty() => {
                    return Err(format!("'{option}' must be a nonempty path"))
                }
                Kind::Path => Value::Path(Path::new(raw)),
                Kind::Text => Value::Text(raw),
                Kind::I2cAddress => Value::Number(u64::from(i2c::address(raw)?)),
                Kind::StressDuration => Value::Number(stress::parse_duration(raw)?),
                Kind::StressTest => Value::StressTest(match raw.as_str() {
                    "cpu" => stress::Test::Cpu,
                    "ram" => stress::Test::Ram,
                    "network" => stress::Test::Network,
                    "storage" => stress::Test::Storage,
                    _ => {
                        return Err(format!(
                            "invalid stress test '{raw}'. Choose cpu, ram, network, or storage."
                        ))
                    }
                }),
                Flag => unreachable!(),
            };
            values.insert(option.as_str(), value);
        }
        Ok(Self(values))
    }

    fn number(&self, option: &str) -> Option<u64> {
        match self.0.get(option) {
            Some(Value::Number(number)) => Some(*number),
            _ => None,
        }
    }

    fn text(&self, option: &str) -> Result<&'a str, String> {
        match self.0.get(option) {
            Some(Value::Text(value)) => Ok(value),
            _ => Err(format!("command requires '{option}'")),
        }
    }

    fn path(&self, option: &str) -> Option<&'a Path> {
        match self.0.get(option) {
            Some(Value::Path(path)) => Some(path),
            _ => None,
        }
    }

    fn flag(&self, option: &str) -> bool {
        matches!(self.0.get(option), Some(Value::Flag))
    }

    fn stress_test(&self) -> Result<Option<stress::Test>, String> {
        use stress::Test::{Cpu, Network, Ram, Storage};

        let test = match self.0.get("--test") {
            Some(Value::StressTest(test)) => *test,
            _ => return Ok(None),
        };
        for (option, permitted) in [
            ("--duration-ms", matches!(test, Cpu | Ram | Network)),
            ("--buffer-kib", test == Ram),
            ("--network-mib", test == Network),
            ("--storage-dir", test == Storage),
            ("--storage-mib", test == Storage),
            ("--storage-sync", test == Storage),
        ] {
            if !permitted && self.0.contains_key(option) {
                return Err(format!(
                    "'{option}' cannot be used with '--test {}'",
                    test.name()
                ));
            }
        }
        Ok(Some(test))
    }

    fn duration(&self, default_ms: u64) -> Duration {
        Duration::from_millis(self.number("--duration-ms").unwrap_or(default_ms))
    }

    fn timeout(&self, default_ms: u64) -> Duration {
        Duration::from_millis(self.number("--timeout-ms").unwrap_or(default_ms))
    }
}

// Metadata commands have no side effects. Readers such as head may close
// stdout early; treat only that condition as an ordinary end of output.
fn metadata_line(args: std::fmt::Arguments<'_>) -> Result<(), String> {
    let mut out = io::stdout().lock();
    match writeln!(out, "{args}").and_then(|_| out.flush()) {
        Ok(()) => Ok(()),
        Err(err) if err.kind() == io::ErrorKind::BrokenPipe => Ok(()),
        Err(err) => Err(format!("could not write CLI metadata to stdout: {err}")),
    }
}

fn help() -> Result<(), String> {
    metadata_line(format_args!(
        "Usage:
  eld-engine capabilities
  eld-engine memory hugepages --size-kib 2048
  eld-engine board firmware
  eld-engine boot uptime
  eld-engine memory capacity
  eld-engine memory thp-policy
  eld-engine memory vmstat
  eld-engine memory vmstat-window --sample-ms 250
  eld-engine pressure
  eld-engine pressure series --samples N --interval-ms MS
  eld-engine hwmon temperature --sensor hwmon0 --channel 1
  eld-engine hwmon voltage --sensor hwmon0 --channel 0
  eld-engine hwmon fan --sensor hwmon0 --channel 1
  eld-engine hwmon power --sensor hwmon0 --channel 1
  eld-engine thermal cooling --device cooling_device0
  eld-engine thermal trip --zone thermal_zone0 --trip 0
  eld-engine thermal throttle --cpu 0
  eld-engine cpu availability
  eld-engine cpu topology --cpu 0
  eld-engine cpu capacity --cpu 0
  eld-engine cpu idle-driver
  eld-engine cpu idle-state --cpu 0 --state 2
  eld-engine cpu idle-accounting --cpu 0 --state 2
  eld-engine cpu smt
  eld-engine cpu self-placement
  eld-engine cpu cache --cpu 0 --index 0
  eld-engine cpufreq policy --policy policy0
  eld-engine cpufreq stats --policy policy0
  eld-engine kernel clocksource
  eld-engine kernel taint
  eld-engine kernel module --name MODULE
  eld-engine numa inventory
  eld-engine fabric rdma-port --device NAME --port NUMBER
  eld-engine accelerator inventory|interfaces
  eld-engine accelerator amdgpu-hwmon --device BDF
  eld-engine accelerator amdgpu-ras-decode --capture-text TEXT
  eld-engine accelerator nvidia-health-decode --device BDF --capture-text TEXT
  eld-engine accelerator tegrastats-decode [--rail LABEL] < saved-tegrastats-line.txt
  eld-engine power ina3221 --node BUS-ADDRESS
  eld-engine inventory ipmi
  eld-engine inventory power-supply --supply AC
  eld-engine inventory [--require-pcie BDF[=VVVV:DDDD][,...] | --board-profile PATH] [--thermal-sample-ms MS] [--evidence-json NEW_PATH]
  eld-engine qualify passive [--board-profile PATH | --require-pcie BDF[=VVVV:DDDD][,...]] [--network-interface NAME [--network-health-sample-ms 1..2000]] [--nvme-controller NAME] [--mmc-card ID] [--edac-controller NAME] [--thermal-sample-ms 1..2000] [--include-timeline]
                             [--include-system-health [--pressure-series-samples N --pressure-series-gap-ms MS]]
                             [--pcie-health-device BDF [--pcie-health-sample-ms MS]]
                             [--evidence-json NEW_PATH] [--run-id HEX32]
  eld-engine qualify plan --profile bring-up|quick|manufacturing|overnight [--include-local-load]
                           [--local-test cpu|ram] [--max-local-load-secs SECONDS]
  eld-engine cpu [--duration-ms MS]
  eld-engine ram [--duration-ms MS] [--buffer-kib KIB]
  eld-engine irq affinity --irq N
  eld-engine irq counts --irq N
  eld-engine ram edac-scrub-rate --controller mc0
  eld-engine ram edac --controller mc0 [--sample-ms MS | --location DIMM_OR_RANK]
  eld-engine storage block-queue --device nvme0n1
  eld-engine storage block-cache --device nvme0n1
  eld-engine storage block-discard-limits --device nvme0n1
  eld-engine storage block-zoned --device nvme0n1
  eld-engine storage block-scheduler --device nvme0n1
  eld-engine storage block-transfer-limits --device nvme0n1
  eld-engine storage block-queue-policy --device nvme0n1
  eld-engine storage block-stats --device nvme0n1
  eld-engine storage block-window --device nvme0n1 --sample-ms 250
  eld-engine storage sata-link --link link1
  eld-engine storage nvme-health --controller nvme0
  eld-engine storage mmc-health --card mmc0:0001
  eld-engine storage nvme-smart-decode < captured-smart-log.bin
  eld-engine storage --dir DIR --size-mib MIB [--sync] [--timeout-ms MS]
  eld-engine network carrier-directions --interface IFACE
  eld-engine network interface-limits --interface IFACE
  eld-engine network interface-assignment --interface IFACE
  eld-engine network link-state --interface IFACE
  eld-engine network health --interface IFACE [--sample-ms MS]
  eld-engine network queues --interface IFACE
  eld-engine network queue-steering --interface IFACE --queue rx-N|tx-N
  eld-engine network driver --interface IFACE
  eld-engine network pci-device --interface NAME
  eld-engine network driver-info --interface eth0
  eld-engine network driver-info-decode < captured-driver-info.bin
  eld-engine network [--size-mib MIB] [--timeout-ms MS]
  eld-engine network peer-server|peer-client --bind IP --peer IP --port N
    --session HEX [--size-mib MIB] [--pings N] [--timeout-ms MS] [--peer-receipt]
  eld-engine uart --device PATH --loopback [--bytes N] [--timeout-ms MS]
  eld-engine i2c adapter --bus 0
  eld-engine i2c hdc2010-decode --capture-hex HEX26
  eld-engine iio humidity-temperature --device iio:deviceN [--timeout-ms MS]
  eld-engine i2c --adapter PATH --address ADDR --fixture
    [--read-bytes N] [--samples N] [--timeout-ms MS]
  eld-engine spi --device PATH --loopback [--bytes N] [--timeout-ms MS]
  eld-engine gpio --pin N [--samples N] [--timeout-ms MS]
  eld-engine gpio --chip PATH --offset N --input-fixture
    [--samples N] [--timeout-ms MS]
  eld-engine camera --device PATH [--frames N] [--timeout-ms MS]
  eld-engine pcie link --device BDF
  eld-engine pcie irqs --device BDF
  eld-engine pcie iommu --device BDF
  eld-engine pcie locality --device BDF
  eld-engine pcie sriov --device BDF
  eld-engine pcie reset-methods --device BDF
  eld-engine pcie aspm-policy
  eld-engine pcie power-state --device BDF
  eld-engine pcie d3cold-policy --device BDF
  eld-engine pcie runtime-pm --device BDF
  eld-engine pcie runtime-pm-window --device BDF --sample-ms 250
  eld-engine pcie health --device BDF [--sample-ms MS | --save-snapshot]
                        [--min-width LANES] [--min-speed-gtps GT_PER_SECOND]
  eld-engine pcie throughput --device BDF --fixture
  eld-engine iio --device NAME --channel INPUT [--samples N] [--timeout-ms MS]
  eld-engine usb link --device 1-3.2
  eld-engine usb link-window --device 1-3.2 --sample-ms 250
  eld-engine usb --device PATH --interface N --out-endpoint ADDR --in-endpoint ADDR
    --loopback [--bytes N] [--timeout-ms MS]
  eld-engine can send|receive --interface IFACE --tx-id ID --rx-id ID
    --session HEX --fixture [--fd] [--frames N] [--timeout-ms MS]
  eld-engine hdmi status --connector NAME
  eld-engine hdmi connector --connector NAME
  eld-engine hdmi capture --device PATH --fixture [--frames N] [--timeout-ms MS]
  eld-engine stress auto [--test cpu|ram|network|storage] [--rounds N | --duration TIME | --duration-secs SEC]
    [--duration-ms MS] [--buffer-kib KIB]
    [--network-mib MIB] [--timeout-ms MS] [--storage-dir DIR --storage-mib MIB [--storage-sync]]

cpu       Single-threaded 32-bit integer throughput
ram       Copy throughput between two equal-sized buffers
storage   Sequential buffered file I/O in the selected directory (1–64 MiB)
network   TCP throughput on 127.0.0.1 (1–64 MiB, default 8)
          peer-server/peer-client measure TCP throughput and application round trips
uart      Verified serial transfer at 115200 8N1 using a dedicated loopback fixture
i2c       Pure read latency using a dedicated fixture and one I2C address
spi       Verified full-duplex SPI throughput using a dedicated loopback fixture
gpio      Userspace input read latency via legacy sysfs or GPIO chardev v2
camera    V4L2 delivery rate, inter-arrival jitter, and driver sequence gaps
pcie      PCIe link speed and width observations. Stock endpoint throughput is unavailable.
iio       Userspace cadence and jitter for raw IIO input samples
usb       Verified bulk throughput on a dedicated usbfs loopback fixture
can       Classic CAN or CAN FD round trips with an isolated SocketCAN peer
hdmi      DRM connector observations or V4L2 capture-fixture delivery measurements
stress    Up to 5 rounds of concurrent CPU, RAM, and TCP loopback (default 3)
          Read-only PCIe, USB and HDMI observations; no device I/O without a separate request
          --duration accepts 30m, 12h, 14d or 2w (whole s/m/h/d/w); --duration-secs accepts 1–{max_duration_secs}
          --duration-ms sets the minimum CPU/RAM/loopback phase time ({default_phase_ms} ms, max {max_phase_ms})
          --test runs one component per round and accepts only its options
          Storage requires both a directory and a total write budget
          --summary-json NEW_PATH saves one private machine-readable run summary
          --events-ndjson NEW_PATH records start, sampled progress and finish
          --cancel-on-stdin-close stops at the next round boundary when the controller closes the stdin pipe
          --run-id HEX32 binds both selected stress evidence files to one controller run

cpu/ram --duration-ms  1–{MAX_DURATION_MS} (default {DEFAULT_DURATION_MS})
ram --buffer-kib       4–32768 per buffer (default 4096)
-h, --help  Show this help
--version   Show the compiled package version",
        max_duration_secs = stress::MAX_DURATION_SECS,
        default_phase_ms = stress::DEFAULT_DURATION_MS,
        max_phase_ms = stress::MAX_DURATION_MS,
    ))
}

fn help_requested(args: &[String]) -> bool {
    matches!(args, [flag] if flag == "--help" || flag == "-h")
}

fn parse_stress(args: &[String]) -> Result<stress::Plan, String> {
    let options = Options::parse("stress auto", args, STRESS_OPTIONS)?;
    let test = options.stress_test()?;
    let duration = options.duration(stress::DEFAULT_DURATION_MS);
    let seconds = options.number("--duration-secs");
    let human_duration = options.number("--duration");
    if seconds.is_some() && human_duration.is_some() {
        return Err("'--duration' cannot be used with '--duration-secs'".into());
    }
    let schedule = match seconds.or(human_duration) {
        Some(seconds) => {
            let timed_option = if human_duration.is_some() {
                "--duration"
            } else {
                "--duration-secs"
            };
            for option in ["--rounds", "--timeout-ms"] {
                if options.number(option).is_some() {
                    return Err(format!("'{option}' cannot be used with '{timed_option}'"));
                }
            }
            stress::Schedule::Timed(Duration::from_secs(seconds))
        }
        None => {
            let count = options.number("--rounds").unwrap_or(stress::DEFAULT_ROUNDS);
            let timeout = options.timeout(stress::DEFAULT_TIMEOUT_MS);
            if test != Some(stress::Test::Storage) && timeout <= duration * count as u32 {
                return Err("'--timeout-ms' must exceed the total scheduled load duration".into());
            }
            stress::Schedule::Rounds { count, timeout }
        }
    };
    let sync = options.flag("--storage-sync");
    let storage = match (
        options.path("--storage-dir"),
        options.number("--storage-mib"),
    ) {
        (Some(path), Some(mib)) => Some(stress::Storage {
            directory: storage::directory(path)?,
            total_bytes: mib * MIB,
            sync,
        }),
        (None, None) if !sync && test != Some(stress::Test::Storage) => None,
        _ => return Err("stress storage requires both '--storage-dir' and '--storage-mib'".into()),
    };
    let run_id = options.text("--run-id").ok();
    if let Some(run_id) = run_id {
        if !crate::qualification::valid_run_id(run_id) {
            return Err("stress run ID must be 32 lowercase hex digits, not all zero".into());
        }
        if options.path("--summary-json").is_none() || options.path("--events-ndjson").is_none() {
            return Err("stress run ID requires both summary and events paths".into());
        }
    }
    Ok(stress::Plan {
        test,
        schedule,
        duration,
        buffer_kib: options
            .number("--buffer-kib")
            .unwrap_or(stress::DEFAULT_BUFFER_KIB),
        network_bytes: options
            .number("--network-mib")
            .unwrap_or(network::DEFAULT_MIB)
            * MIB,
        storage,
        summary_path: options.path("--summary-json").map(Path::to_path_buf),
        events_path: options.path("--events-ndjson").map(Path::to_path_buf),
        cancel_on_stdin_close: options.flag("--cancel-on-stdin-close"),
        run_id: run_id.map(str::to_owned),
    })
}

fn capabilities() -> String {
    use crate::pcie_health::json_string;
    format!(
        concat!(
            r#"{{"capabilities_schema_version":1,"package_version":{},"architecture":{},"os_target":{},"hardware_availability":"not_checked","contracts":{{"#,
            r#""passive_qualification":{{"observation_schema":1,"evidence_schema":1,"run_id":"hex32","max_evidence_bytes":{}}},"#,
            r#""qualification_plan":{{"schema":1,"execution":"preview_only"}},"#,
            r#""storage_nvme_smart_decode":{{"schema":1,"input":"offline_page","input_bytes":{}}},"#,
            r#""passive_nvme_controller":{{"schema":1,"flag":"--nvme-controller","scope":"selected_sysfs_attributes_only"}},"#,
            r#""passive_mmc_health":{{"schema":1,"flag":"--mmc-card","scope":"cached_sysfs_only"}},"#,
            r#""storage_mmc_health":{{"schema":1,"input":"named_mmc_card"}},"#,
            r#""passive_system_health":{{"schema":1,"flag":"--include-system-health","numa_schema":1,"pressure_schema":1}},"#,
            r#""offline_nvidia_health":{{"schema":1,"input":"normalized_nvml_v1_literal","max_bytes":{}}},"#,
            r#""offline_amdgpu_ras":{{"schema":1,"input":"literal_capture_text","max_bytes":{}}},"#,
            r#""passive_rdma_port":{{"schema":1,"scope":"explicit_local_port_only"}},"#,
            r#""passive_pcie_irqs":{{"schema":1,"scope":"explicit_pci_function_only","max_vectors":1024}},"#,
            r#""passive_pcie_iommu":{{"schema":1,"scope":"one_kernel_group","max_members":1024}},"#,
            r#""passive_pcie_locality":{{"schema":1,"scope":"explicit_pci_function_only"}},"#,
            r#""passive_pcie_sriov":{{"schema":1,"scope":"explicit_pci_function_only"}},"#,
            r#""passive_pcie_aspm_policy":{{"schema":1,"scope":"global_sysfs_setting_only"}}, "#,
            r#""passive_pcie_reset_methods":{{"schema":1,"scope":"explicit_pci_function_only"}},"#,
            r#""passive_pci_d3cold_policy":{{"schema":1,"scope":"kernel_policy_bit_only"}},"#,
            r#""passive_pci_power_state":{{"schema":1,"scope":"kernel_reported_d_state_only"}},"#,
            r#""passive_pcie_runtime_pm":{{"schema":1,"scope":"explicit_pci_function_only"}},"#,
            r#""passive_pcie_runtime_pm_window":{{"schema":1,"scope":"explicit_pci_function_only","max_wait_ms":2000}},"#,
            r#""passive_accelerator_inventory":{{"schema":1,"scope":"pci_class_metadata_only"}},"#,
            r#""passive_hdmi_connector":{{"schema":1,"scope":"selected_drm_attributes_only"}}, "#,
            r#""passive_accelerator_interfaces":{{"schema":1,"scope":"kernel_registration_only"}},"#,
            r#""passive_pcie_health":{{"schema":1,"max_sample_wait_ms":2000}},"#,
            r#""passive_edac_scrub_rate":{{"schema":1,"scope":"legacy_controller_attribute_only"}},"#,
            r#""passive_edac_health":{{"schema":1,"flag":"--edac-controller","scope":"selected_snapshot"}},"#,
            r#""passive_edac_window":{{"schema":1,"scope":"selected_controller","max_sample_wait_ms":2000}},"#,
            r#""offline_tegrastats":{{"schema":1,"input":"saved_single_line","max_input_line_bytes":{}}},"#,
            r#""pcie_saved_snapshot":{{"schema":1,"flag":"--save-snapshot","continuity_metadata":"private_export"}},"#,
            r#""network_peer_receipt":{{"schema":1,"flag":"--peer-receipt","traffic":"explicit_peer_only"}},"#,
            r#""passive_observation_timeline":{{"schema":1,"flag":"--include-timeline","execution":"sequential"}},"#,
            r#""passive_board_firmware":{{"schema":1,"scope":"dmi_bios_metadata","sample_relation":"separate_reads"}}, "#,
            r#""passive_boot_uptime":{{"schema":1,"scope":"procfs_uptime","unit":"centiseconds"}}, "#,
            r#""passive_memory_capacity":{{"schema":1,"scope":"procfs_meminfo"}},"#,
            r#""passive_hugetlb_pool":{{"schema":1,"scope":"explicit_page_size_only"}},"#,
            r#""passive_cpu_cache":{{"schema":1,"scope":"kernel_cache_labels_only","sample_relation":"separate_reads"}},"#,
            r#""passive_cpu_topology":{{"schema":1,"scope":"kernel_labels_only","sample_relation":"separate_reads"}},"#,
            r#""passive_cpu_capacity":{{"schema":1,"scope":"kernel_scheduler_scale","kernel_abi_optional":true,"performance_measured":false}},"#,
            r#""passive_cpu_idle_driver":{{"schema":1,"scope":"kernel_cpuidle_policy_labels","kernel_abi_optional":true,"runtime_residency_measured":false}},"#,
            r#""passive_cpu_self_placement":{{"schema":1,"scope":"calling_thread_only","kernel_abi_optional":true,"host_topology_assessed":false}},"#,
            r#""passive_cpu_smt":{{"schema":1,"scope":"kernel_smt_status","kernel_abi_optional":true,"topology_verified":false}},"#,
            r#""passive_cpu_idle_accounting":{{"schema":1,"scope":"kernel_cpuidle_accounting","kernel_abi_optional":true,"hardware_residency_measured":false}},"#,
            r#""passive_cpu_idle_state":{{"schema":1,"scope":"kernel_idle_state_descriptor","kernel_abi_optional":true,"runtime_residency_measured":false}},"#,
            r#""passive_cpu_availability":{{"schema":1,"scope":"kernel_cpu_masks_only","sample_relation":"separate_reads"}},"#,
            r#""passive_cpufreq_policy":{{"schema":1,"scope":"explicit_policy_only","unit":"kHz"}},"#,
            r#""passive_cpufreq_stats":{{"schema":1,"scope":"explicit_policy_only","sample_relation":"separate_reads"}},"#,
            r#""passive_kernel_module_labels":{{"schema":1,"scope":"explicit_module_only"}},"#,
            r#""passive_irq_affinity":{{"schema":1,"scope":"explicit_irq_only","sample_relation":"separate_reads"}},"#,
            r#""passive_irq_counts":{{"schema":1,"scope":"explicit_irq_only","sample_relation":"single_proc_read","max_cpu_columns":4096}},"#,
            r#""passive_kernel_clocksource":{{"schema":1,"scope":"clocksource0_sysfs","sample_relation":"separate_reads"}}, "#,
            r#""passive_kernel_taint":{{"schema":1,"scope":"current_kernel_only"}}, "#,
            r#""stress_cooperative_stop":{{"schema":1,"flag":"--cancel-on-stdin-close","transport":"owned_stdin_pipe","boundary":"before_next_round","completion":"cancelled_nonzero"}},"#,
            r#""stress_evidence_run_id":{{"schema":1,"flag":"--run-id","id":"nonzero_hex32","scope":"summary_and_events"}},"#,
            r#""passive_block_queue_policy":{{"schema":1,"scope":"kernel_queue_policy_labels_only","state_change":"none"}},"#,
            r#""passive_block_transfer_limits":{{"schema":1,"scope":"kernel_queue_transfer_limits_only","value_encoding":"decimal_string","state_change":"none"}},"#,
            r#""passive_block_scheduler":{{"schema":1,"scope":"kernel_queue_scheduler_labels_only","state_change":"none"}},"#,
            r#""passive_block_zoned":{{"schema":1,"scope":"kernel_queue_labels_only","count_encoding":"decimal_string","zone_command_issued":false}},"#,
            r#""passive_block_discard_limits":{{"schema":1,"scope":"kernel_queue_limits_only","value_encoding":"decimal_string","discard_issued":false}},"#,
            r#""passive_block_queue_cache":{{"schema":1,"scope":"kernel_queue_labels_only","durability_tested":false}},"#,
            r#""passive_block_queue_profile":{{"schema":1,"scope":"selected_queue_attributes_only"}},"#,
            r#""passive_block_io_counters":{{"schema":1,"scope":"block_layer_counters_only"}},"#,
            r#""passive_block_io_window":{{"schema":1,"minimum_wait_ms":1,"maximum_wait_ms":2000,"identity":"boot_diskseq_sysfs_inode"}},"#,
            r#""passive_sata_link_speed":{{"schema":1,"scope":"libata_sysfs_attributes_only"}},"#,
            r#""passive_usb_device_link":{{"schema":1,"scope":"kernel_reported_speed_only"}},"#,
            r#""passive_usb_device_link_window":{{"schema":1,"maximum_wait_ms":2000,"scope":"same_observed_sysfs_registration"}},"#,
            r#""iio_humidity_temperature":{{"schema":1,"scope":"explicit_bound_linux_iio_device","sample_relation":"separate_reads","raw_bus_fallback":false}},"#,
            r#""offline_hdc2010_capture":{{"schema":1,"input":"literal_hex","input_bytes":13}},"#,
            r#""passive_i2c_adapter_label":{{"schema":1,"scope":"logical_adapter_metadata_only"}},"#,
            r#""passive_vmstat_window":{{"schema":1,"max_sample_wait_ms":2000}},"#,
            r#""passive_vmstat_reclaim":{{"schema":1,"scope":"system_wide_vm_event_counters"}},"#,
            r#""passive_thp_policy":{{"schema":1,"scope":"global_sysfs_settings_only"}},"#,
            r#""passive_cpu_thermal_throttle":{{"schema":1,"scope":"explicit_logical_cpu_only"}},"#,
            r#""passive_power_supply_state":{{"schema":1,"scope":"selected_sysfs_status_only","state_change":"none"}},"#,
            r#""passive_ipmi_class_inventory":{{"schema":1,"scope":"sysfs_class_registrations_only","bmc_commands":false}},"#,
            r#""passive_thermal_trip":{{"schema":1,"scope":"kernel_trip_attributes_only","sample_relation":"separate_reads"}},"#,
            r#""passive_thermal_cooling_state":{{"schema":1,"scope":"explicit_cooling_device_only"}},"#,
            r#""passive_hwmon_voltage":{{"schema":1,"scope":"explicit_sensor_channel_only","unit":"millivolt"}},"#,
            r#""passive_hwmon_fan":{{"schema":1,"scope":"explicit_sensor_channel_only","unit":"rpm"}},"#,
            r#""passive_hwmon_power":{{"schema":1,"scope":"explicit_sensor_channel_only","unit":"microwatt"}},"#,
            r#""passive_hwmon_temperature":{{"schema":2,"scope":"explicit_sensor_channel_only","unit":"unknown"}},"#,
            r#""passive_thermal_window":{{"schema":1,"max_sample_wait_ms":2000,"qualification_flag":"--thermal-sample-ms"}},"#,
            r#""passive_network_driver_binding":{{"schema":1,"scope":"explicit_interface_only"}},"#,
            r#""passive_network_pci_device":{{"schema":1,"scope":"explicit_interface_only"}},"#,
            r#""offline_network_driver_info":{{"schema":1,"scope":"saved_capture_only","bytes":196,"byte_order":"little_endian"}},"#,
            r#""passive_network_queue_topology":{{"schema":1,"scope":"explicit_interface_only"}},"#,
            r#""passive_network_queue_steering":{{"schema":1,"scope":"explicit_queue_only","max_mask_bits":4096}},"#,
            r#""passive_network_interface_limits":{{"schema":1,"scope":"explicit_interface_only","sample_relation":"separate_reads"}}, "#,
            r#""passive_network_link_state":{{"schema":1,"scope":"explicit_interface_only","sample_relation":"separate_reads"}}, "#,
            r#""passive_network_interface_assignment":{{"schema":1,"scope":"explicit_interface_only","sample_relation":"separate_reads"}}, "#,
            r#""passive_network_carrier_directions":{{"schema":1,"scope":"explicit_interface_only","sample_relation":"separate_reads"}}, "#,
            r#""passive_network_driver_info":{{"schema":1,"scope":"driver_reported_labels_only","abi_supported":{}}},"#,
            r#""passive_network_health":{{"schema":1,"max_sample_wait_ms":2000,"qualification_flag":"--network-health-sample-ms"}},"#,
            r#""passive_pcie_expectation":{{"schema":1,"flag":"--require-pcie"}},"#,
            r#""pressure_series":{{"schema":1,"max_samples":{},"max_gap_ms":{},"qualification_flag":"--pressure-series-samples"}}}}}}"#,
        ),
        json_string(env!("CARGO_PKG_VERSION")),
        json_string(std::env::consts::ARCH),
        json_string(std::env::consts::OS),
        crate::qualification::MAX_EVIDENCE_BYTES,
        crate::nvme_health::SMART_PAGE_BYTES,
        crate::nvidia_capture::MAX_CAPTURE_BYTES,
        crate::ras_capture::LIMIT,
        crate::tegrastats_capture::LIMIT,
        crate::network_driver_live::SUPPORTED,
        crate::pressure::MAX_SAMPLES,
        crate::pressure::MAX_INTERVAL_MS,
    )
}

pub(crate) fn run() -> Result<(), String> {
    let args: Vec<String> = env::args_os()
        .skip(1)
        .map(|arg| arg.into_string().map_err(|_| "arguments must be UTF-8"))
        .collect::<Result<_, _>>()?;
    if args.is_empty() || help_requested(&args) {
        help()?;
        return Ok(());
    }
    if matches!(args.as_slice(), [flag] if flag == "--version") {
        return metadata_line(format_args!("eld-engine {}", env!("CARGO_PKG_VERSION")));
    }
    let (command, args) = args.split_first().expect("command is present");
    let (spec, subject) = match command.as_str() {
        "board" => match args {
            [mode] if mode == "firmware" => return crate::inventory::run_board_firmware(),
            _ => return Err("expected 'board firmware'. See --help.".into()),
        },
        "boot" => match args {
            [mode] if mode == "uptime" => return crate::inventory::run_boot_uptime(),
            _ => return Err("expected 'boot uptime'. See --help.".into()),
        },
        "memory" => match args {
            [mode] if mode == "capacity" => return crate::inventory::run_memory_capacity(),
            [mode, rest @ ..] if mode == "hugepages" => {
                let opts = Options::parse("memory hugepages", rest, HUGEPAGE_OPTIONS)?;
                return crate::hugepage_pool::run(
                    opts.number("--size-kib").ok_or("missing --size-kib")?,
                );
            }
            [mode, rest @ ..] if mode == "vmstat-window" => {
                let opts = Options::parse(
                    "memory vmstat-window",
                    rest,
                    &[("--sample-ms", Number(1, crate::vmstat_reclaim::MAX_WAIT_MS))],
                )?;
                return crate::vmstat_reclaim::run_window(
                    opts.number("--sample-ms").ok_or("vmstat-window requires --sample-ms")?,
                );
            }
            [mode] if mode == "vmstat" => {
                crate::vmstat_reclaim::run();
                return Ok(());
            }
            [mode] if mode == "thp-policy" => {
                crate::thp_policy::run();
                return Ok(());
            }
            _ => {
                return Err("expected memory hugepages with an explicit size, thp-policy, vmstat, or vmstat-window".into())
            }
        },
        "kernel" => match args {
            [mode] if mode == "clocksource" => return crate::inventory::run_clocksource(),
            [mode] if mode == "taint" => return crate::kernel_taint::run(),
            [mode, flag, name] if mode == "module" && flag == "--name" => {
                return crate::kernel_module::run(name);
            }
            _ => return Err("expected kernel clocksource, kernel taint, or kernel module --name MODULE".into()),
        },
        "cpufreq" => match args {
            [mode, rest @ ..] if mode == "policy" => {
                let opts = Options::parse("cpufreq policy", rest, &[("--policy", Kind::Text)])?;
                return crate::cpufreq_policy::run(opts.text("--policy")?);
            }
            [mode, rest @ ..] if mode == "stats" => {
                let opts = Options::parse("cpufreq stats", rest, &[("--policy", Kind::Text)])?;
                return crate::cpufreq_policy::run_stats(opts.text("--policy")?);
            }
            _ => return Err("expected cpufreq policy or stats with an explicit policy".into()),
        },
        "thermal" => match args {
            [mode, rest @ ..] if mode == "cooling" => {
                let opts = Options::parse("thermal cooling", rest, &[("--device", Kind::Text)])?;
                return crate::thermal_cooling::run(opts.text("--device")?);
            }
            [mode, rest @ ..] if mode == "throttle" => {
                let opts = Options::parse(
                    "thermal throttle",
                    rest,
                    &[("--cpu", Number(0, crate::thermal_throttle::MAX_CPU))],
                )?;
                return crate::thermal_throttle::run(opts.number("--cpu").ok_or("missing --cpu")?);
            }
            [mode, rest @ ..] if mode == "trip" => {
                let opts = Options::parse("thermal trip", rest,
                    &[("--zone", Kind::Text), ("--trip", Number(0, crate::thermal_trip::MAX_TRIP))])?;
                return crate::thermal_trip::run(opts.text("--zone")?, opts.number("--trip").ok_or("missing --trip")?);
            }
            _ => return Err("expected thermal cooling, trip or throttle with explicit selection".into()),
        },
        "hwmon" => {
            match args {
                [mode, rest @ ..] if matches!(mode.as_str(), "temperature" | "fan" | "power" | "voltage") => {
                    let (label, reading) = match mode.as_str() {
                        "fan" => ("hwmon fan", crate::hwmon::Reading::Fan),
                        "power" => ("hwmon power", crate::hwmon::Reading::Power),
                        "voltage" => ("hwmon voltage", crate::hwmon::Reading::Voltage),
                        _ => ("hwmon temperature", crate::hwmon::Reading::Temperature),
                    };
                    let voltage_options = [("--sensor", Kind::Text), ("--channel", Kind::Number(0, 32))];
                    let options = if matches!(reading, crate::hwmon::Reading::Voltage) {
                        &voltage_options
                    } else { HWMON_CHANNEL_OPTIONS };
                    let opts = Options::parse(label, rest, options)?;
                    let sensor = opts.text("--sensor")?;
                    let channel = opts.number("--channel").ok_or("missing --channel")?;
                    return crate::hwmon::run(sensor, channel, reading);
                }
                _ => return Err(
                    "expected hwmon temperature, fan, power or voltage with explicit sensor and channel"
                        .into(),
                ),
            }
        }
        "capabilities" => {
            if matches!(args, [flag] if flag == "--help" || flag == "-h") {
                return metadata_line(format_args!(
                    "Usage: eld-engine capabilities\nPrint one JSON record describing compiled diagnostic contracts.\nNo hardware is probed and no report is written."
                ));
            }
            Options::parse("capabilities", args, &[])?;
            return metadata_line(format_args!("{}", capabilities()));
        }
        "numa" => {
            let (sub, rest) = args.split_first().ok_or("expected numa inventory")?;
            if sub != "inventory" {
                return Err("expected numa inventory".into());
            }
            Options::parse("numa inventory", rest, &[])?;
            crate::numa::run();
            return Ok(());
        }
        "pressure" if args.first().map_or(false, |v| v == "series") => {
            use crate::pressure::{self, MAX_INTERVAL_MS, MAX_SAMPLES, MIN_INTERVAL_MS};
            let opt = Options::parse(
                "pressure series",
                &args[1..],
                &[
                    ("--samples", Number(2, MAX_SAMPLES)),
                    ("--interval-ms", Number(MIN_INTERVAL_MS, MAX_INTERVAL_MS)),
                ],
            )?;
            let count = opt
                .number("--samples")
                .ok_or("pressure series requires --samples")?;
            let gap = opt
                .number("--interval-ms")
                .ok_or("pressure series requires --interval-ms")?;
            println!("{}", pressure::series(count, gap)?);
            return Ok(());
        }
        "pressure" => {
            Options::parse("pressure", args, &[])?;
            crate::pressure::run();
            return Ok(());
        }
        "usb" if args.first().map(String::as_str) == Some("link-window") => {
            let opts = Options::parse(
                "usb link-window",
                &args[1..],
                &[("--device", Kind::Text), ("--sample-ms", Number(1, 2000))],
            )?;
            return crate::usb_link::run_window(
                opts.text("--device")?,
                opts.number("--sample-ms").ok_or("usb link-window requires --sample-ms")?,
            );
        }
        "usb" if args.first().map(String::as_str) == Some("link") => {
            let opts = Options::parse("usb link", &args[1..], &[("--device", Kind::Text)])?;
            return crate::usb_link::run(opts.text("--device")?);
        }
        "iio" if args.first().map(String::as_str) == Some("humidity-temperature") => {
            let opts = Options::parse(
                "iio humidity-temperature",
                &args[1..],
                &[("--device", Kind::Text), ("--timeout-ms", Number(1, 30000))],
            )?;
            println!("{}", crate::hdc2010_iio::report(
                opts.text("--device")?,
                Deadline::after(opts.timeout(5000)),
            )?);
            return Ok(());
        }
        "i2c" if args.first().map(String::as_str) == Some("hdc2010-decode") => {
            let opts = Options::parse(
                "i2c hdc2010-decode",
                &args[1..],
                &[("--capture-hex", Kind::Text)],
            )?;
            println!("{}", crate::hdc2010_capture::decode(opts.text("--capture-hex")?)?);
            return Ok(());
        }
        "i2c" if args.first().map(String::as_str) == Some("adapter") => {
            let opts = Options::parse(
                "i2c adapter",
                &args[1..],
                &[("--bus", Number(0, u64::from(u32::MAX)))],
            )?;
            let bus = opts.number("--bus").ok_or("i2c adapter requires --bus")?;
            crate::i2c_adapter::run(bus as u32);
            return Ok(());
        }
        "fabric" if args.first().map(String::as_str) == Some("rdma-port") => {
            let opts = Options::parse(
                "fabric rdma-port",
                &args[1..],
                &[
                    ("--device", Kind::Text),
                    ("--port", Number(0, u64::from(u32::MAX))),
                ],
            )?;
            let port = opts
                .number("--port")
                .ok_or("fabric rdma-port requires --port")?;
            println!(
                "{}",
                crate::rdma_port::snapshot(
                    std::path::Path::new("/sys"),
                    opts.text("--device")?,
                    port
                )?
            );
            return Ok(());
        }
        "accelerator" => {
            match args {
                [mode] if mode == "inventory" => crate::accelerator::run(),
                [mode] if mode == "interfaces" => crate::accelerator_interfaces::run(),
                [mode, rest @ ..] if mode == "tegrastats-decode" => {
                    let options = Options::parse(
                        "accelerator tegrastats-decode", rest, &[("--rail", Kind::Text)],
                    )?;
                    return crate::tegrastats_capture::run(options.text("--rail").ok());
                }
                [mode, rest @ ..] if mode == "nvidia-health-decode" => {
                    let options = Options::parse(
                        "accelerator nvidia-health-decode", rest,
                        &[("--device", Kind::Text), ("--capture-text", Kind::Text)],
                    )?;
                    println!("{}", crate::nvidia_capture::decode(options.text("--device")?, options.text("--capture-text")?)?);
                }
                [mode, rest @ ..] if mode == "amdgpu-ras-decode" => {
                    let options = Options::parse(
                        "accelerator amdgpu-ras-decode",
                        rest,
                        &[("--capture-text", Kind::Text)],
                    )?;
                    println!("{}", crate::ras_capture::decode(options.text("--capture-text")?)?);
                }
                [mode, rest @ ..] if mode == "amdgpu-hwmon" => {
                    let options = Options::parse("accelerator amdgpu-hwmon", rest, PCIE_LINK_OPTIONS)?;
                    crate::accelerator_telemetry::run(options.text("--device")?)?;
                }
                _ => {
                    return Err(
                        "expected an accelerator subcommand: inventory, interfaces, amdgpu-hwmon, amdgpu-ras-decode, nvidia-health-decode, or tegrastats-decode. See --help."
                            .into(),
                    )
                }
            }
            return Ok(());
        }
        "power" if args.first().map_or(false, |name| name == "ina3221") => {
            let options = Options::parse("power ina3221", &args[1..], &[("--node", Kind::Text)])?;
            crate::ina3221::run(options.text("--node")?)?;
            return Ok(());
        }
        "inventory" => {
            if args.first().map_or(false, |name| name == "power-supply") {
                let options = Options::parse("inventory power-supply", &args[1..], &[("--supply", Kind::Text)])?;
                return crate::power_supply::run(options.text("--supply")?);
            }
            if matches!(args, [mode] if mode == "ipmi") {
                crate::ipmi_inventory::run();
                return Ok(());
            }
            let options = Options::parse("inventory", args, INVENTORY_OPTIONS)?;
            crate::inventory::run(
                options.text("--require-pcie").ok(),
                options.path("--board-profile"),
                options.number("--thermal-sample-ms"),
                options.path("--evidence-json"),
            )?;
            return Ok(());
        }
        "qualify" if args.first().map_or(false, |role| role == "plan") => {
            let options = Options::parse("qualify plan", &args[1..], QUALIFICATION_PLAN_OPTIONS)?;
            println!(
                "{}",
                crate::qualification::render(
                    options.text("--profile")?,
                    options.flag("--include-local-load"),
                    options.text("--local-test").ok(),
                    options.number("--max-local-load-secs"),
                )?
            );
            return Ok(());
        }
        "qualify" if args.first().map_or(false, |role| role == "passive") => {
            let options =
                Options::parse("qualify passive", &args[1..], QUALIFICATION_PASSIVE_OPTIONS)?;
            let sample = options.number("--pcie-health-sample-ms");
            let device = options.text("--pcie-health-device").ok();
            if device.is_none() && sample.is_some() {
                return Err("--pcie-health-sample-ms requires --pcie-health-device".into());
            }
            use crate::qualification::BoardScope;
            let board = match (
                options.path("--board-profile"),
                options.text("--require-pcie").ok(),
            ) {
                (Some(_), Some(_)) => {
                    return Err("--require-pcie and --board-profile cannot be combined".into())
                }
                (Some(path), None) => BoardScope::Profile(path),
                (None, Some(expected)) => BoardScope::RequiredPcie(expected),
                (None, None) => BoardScope::None,
            };
            use crate::qualification::SystemHealthScope;
            let health = match (
                options.flag("--include-system-health"),
                options.number("--pressure-series-samples"),
                options.number("--pressure-series-gap-ms"),
            ) {
                (true, Some(count), Some(gap_ms)) => SystemHealthScope::WithPressureSeries { count, gap_ms },
                (true, None, None) => SystemHealthScope::Snapshot,
                (false, None, None) => SystemHealthScope::None,
                _ => return Err("pressure series requires --include-system-health and both pressure-series options".into()),
            };
            let network = options.text("--network-interface").ok();
            let network_wait = options.number("--network-health-sample-ms");
            if network_wait.is_some() && network.is_none() {
                return Err("--network-health-sample-ms requires --network-interface".into());
            }
            crate::qualification::run_passive(
                board,
                network.map(|name| (name, network_wait)),
                options.text("--nvme-controller").ok(),
                options.path("--evidence-json"),
                options.text("--run-id").ok(),
                crate::qualification::HealthOptions {
                    mmc_card: options.text("--mmc-card").ok(),
                    edac_controller: options.text("--edac-controller").ok(),
                    system: health,
                    include_timeline: options.flag("--include-timeline"),
                    thermal_wait_ms: options.number("--thermal-sample-ms"),
                },
                device.map(|bdf| (bdf, sample)),
            )?;
            return Ok(());
        }
        "qualify" => return Err("expected 'qualify plan' or 'qualify passive'. See --help.".into()),
        "irq" if args.first().map_or(false, |role| role == "affinity") => {
            if help_requested(&args[1..]) {
                help()?;
                return Ok(());
            }
            let options = Options::parse(
                "irq affinity",
                &args[1..],
                &[("--irq", Number(0, crate::irq_affinity::MAX_IRQ))],
            )?;
            let irq = options.number("--irq").ok_or("provide --irq with one Linux IRQ number")?;
            crate::irq_affinity::run(irq);
            return Ok(());
        }
        "irq" if args.first().map_or(false, |role| role == "counts") => {
            if help_requested(&args[1..]) {
                help()?;
                return Ok(());
            }
            let options = Options::parse(
                "irq counts",
                &args[1..],
                &[("--irq", Number(0, crate::irq_affinity::MAX_IRQ))],
            )?;
            let irq = options.number("--irq").ok_or("provide --irq with one Linux IRQ number")?;
            crate::irq_counts::run(irq);
            return Ok(());
        }
        "irq" => return Err("expected 'irq affinity' or 'irq counts'. See --help.".into()),
        "cpu" if args.first().map_or(false, |mode| mode == "availability") => {
            match &args[1..] {
                [] => crate::cpu_availability::run(),
                [flag] if flag == "--help" || flag == "-h" => help()?,
                _ => return Err("cpu availability takes no options".into()),
            }
            return Ok(());
        }
        "cpu" if args.first().map_or(false, |mode| mode == "topology") => {
            if help_requested(&args[1..]) { help()?; return Ok(()); }
            let opts = Options::parse("cpu topology", &args[1..],
                &[("--cpu", Number(0, crate::cpu_topology::MAX_CPU))])?;
            return crate::cpu_topology::run(opts.number("--cpu").ok_or("missing --cpu")?);
        }
        "cpu" if args.first().map_or(false, |mode| mode == "capacity") => {
            if help_requested(&args[1..]) {
                help()?;
                return Ok(());
            }
            let opts = Options::parse(
                "cpu capacity",
                &args[1..],
                &[("--cpu", Number(0, crate::cpu_topology::MAX_CPU))],
            )?;
            crate::cpu_capacity::run(opts.number("--cpu").ok_or("missing --cpu")?);
            return Ok(());
        }
        "cpu" if args.first().map_or(false, |mode| mode == "idle-driver") => {
            Options::parse("cpu idle-driver", &args[1..], &[])?;
            crate::cpu_idle::run_driver();
            return Ok(());
        }
        "cpu" if args.first().map_or(false, |mode| mode == "self-placement") => {
            if help_requested(&args[1..]) { help()?; return Ok(()); }
            Options::parse("cpu self-placement", &args[1..], &[])?;
            crate::cpu_self_placement::run();
            return Ok(());
        }
        "cpu" if args.first().map_or(false, |mode| mode == "smt") => {
            if help_requested(&args[1..]) { help()?; return Ok(()); }
            Options::parse("cpu smt", &args[1..], &[])?;
            crate::cpu_smt::run();
            return Ok(());
        }
        "cpu" if args.first().map_or(false, |mode| mode == "idle-accounting") => {
            if help_requested(&args[1..]) { help()?; return Ok(()); }
            let opts=Options::parse("cpu idle-accounting", &args[1..], &[
                ("--cpu", Number(0, crate::cpu_topology::MAX_CPU)),
                ("--state", Number(0, crate::cpu_idle::MAX_STATE)),
            ])?;
            return crate::cpu_idle::run_accounting(opts.number("--cpu").ok_or("missing --cpu")?,
                opts.number("--state").ok_or("missing --state")?);
        }
        "cpu" if args.first().map_or(false, |mode| mode == "idle-state") => {
            if help_requested(&args[1..]) { help()?; return Ok(()); }
            let opts=Options::parse("cpu idle-state", &args[1..], &[
                ("--cpu", Number(0, crate::cpu_topology::MAX_CPU)),
                ("--state", Number(0, crate::cpu_idle::MAX_STATE)),
            ])?;
            return crate::cpu_idle::run(opts.number("--cpu").ok_or("missing --cpu")?,
                opts.number("--state").ok_or("missing --state")?);
        }
        "cpu" if args.first().map_or(false, |mode| mode == "cache") => {
            if help_requested(&args[1..]) { help()?; return Ok(()); }
            let opts = Options::parse("cpu cache", &args[1..],
                &[("--cpu", Number(0, crate::cpu_topology::MAX_CPU)),
                  ("--index", Number(0, crate::cpu_cache::MAX_INDEX))])?;
            return crate::cpu_cache::run(opts.number("--cpu").ok_or("missing --cpu")?,
                opts.number("--index").ok_or("missing --index")?);
        }
        "cpu" => (CPU_OPTIONS, Subject::Cpu),
        "ram" if args.first().map_or(false, |role| role == "edac-scrub-rate") => {
            if help_requested(&args[1..]) { help()?; return Ok(()); }
            let options = Options::parse("ram edac-scrub-rate", &args[1..], &[("--controller", Kind::Text)])?;
            return crate::edac::run_scrub_rate(options.text("--controller")?);
        }
        "ram" if args.first().map_or(false, |role| role == "edac") => {
            if help_requested(&args[1..]) {
                help()?;
                return Ok(());
            }
            let options = Options::parse(
                "ram edac",
                &args[1..],
                &[
                    ("--controller", Kind::Text),
                    ("--location", Kind::Text),
                    ("--sample-ms", Number(1, crate::edac::MAX_WAIT_MS)),
                ],
            )?;
            return crate::edac::run(
                options.text("--controller")?,
                options.number("--sample-ms"),
                options.text("--location").ok(),
            );
        }
        "ram" => (RAM_OPTIONS, Subject::Ram),
        "storage" if args.first().map_or(false, |role| role == "block-queue-policy") => {
            let options = Options::parse(
                "storage block-queue-policy",
                &args[1..],
                &[("--device", Kind::Text)],
            )?;
            return crate::block_queue_policy::run(options.text("--device")?);
        }
        "storage" if args.first().map_or(false, |role| role == "block-transfer-limits") => {
            let options = Options::parse(
                "storage block-transfer-limits",
                &args[1..],
                &[("--device", Kind::Text)],
            )?;
            return crate::block_transfer_limits::run(options.text("--device")?);
        }
        "storage" if args.first().map_or(false, |role| role == "block-scheduler") => {
            let options = Options::parse("storage block-scheduler", &args[1..], &[("--device", Kind::Text)])?;
            return crate::block_scheduler::run(options.text("--device")?);
        }
        "storage" if args.first().map_or(false, |role| role == "block-zoned") => {
            let options = Options::parse("storage block-zoned", &args[1..], &[("--device", Kind::Text)])?;
            return crate::block_zoned::run(options.text("--device")?);
        }
        "storage" if args.first().map_or(false, |role| role == "block-discard-limits") => {
            let options = Options::parse("storage block-discard-limits", &args[1..], &[("--device", Kind::Text)])?;
            return crate::block_discard_limits::run(options.text("--device")?);
        }
        "storage" if args.first().map_or(false, |role| role == "block-cache") => {
            let options = Options::parse("storage block-cache", &args[1..], &[("--device", Kind::Text)])?;
            return crate::block_queue_cache::run(options.text("--device")?);
        }
        "storage" if args.first().map_or(false, |role| role == "block-queue") => {
            let options = Options::parse("storage block-queue", &args[1..], &[("--device", Kind::Text)])?;
            return crate::block_stats::run_profile(options.text("--device")?);
        }
        "storage" if args.first().map_or(false, |role| role == "block-stats") => {
            let options = Options::parse(
                "storage block-stats",
                &args[1..],
                &[("--device", Kind::Text)],
            )?;
            return crate::block_stats::run(options.text("--device")?);
        }
        "storage" if args.first().map_or(false, |role| role == "block-window") => {
            let options = Options::parse("storage block-window", &args[1..], &[
                ("--device", Kind::Text), ("--sample-ms", Number(1, crate::block_window::MAX_WAIT_MS)),
            ])?;
            return crate::block_window::run(
                options.text("--device")?, options.number("--sample-ms").ok_or("missing --sample-ms")?,
            );
        }
        "storage" if args.first().map_or(false, |role| role == "sata-link") => {
            let options =
                Options::parse("storage sata-link", &args[1..], &[("--link", Kind::Text)])?;
            return crate::sata_link::run(options.text("--link")?);
        }
        "storage" if args.first().map_or(false, |role| role == "nvme-health") => {
            let options = Options::parse("storage nvme-health", &args[1..], NVME_HEALTH_OPTIONS)?;
            return crate::nvme_health::run(options.text("--controller")?);
        }
        "storage"
            if args
                .first()
                .map_or(false, |role| role == "nvme-smart-decode") =>
        {
            Options::parse("storage nvme-smart-decode", &args[1..], &[])?;
            return crate::nvme_health::decode_stdin();
        }
        "storage" if args.first().map_or(false, |role| role == "mmc-health") => {
            let options =
                Options::parse("storage mmc-health", &args[1..], &[("--card", Kind::Text)])?;
            return crate::mmc_health::run(options.text("--card")?);
        }
        "storage" => (STORAGE_OPTIONS, Subject::Storage),
        "network" => match args.split_first() {
            Some((role, args)) if role == "interface-limits" => {
                let options = Options::parse("network interface-limits", args, &[("--interface", Kind::Text)])?;
                return crate::network_health::run_interface_limits(options.text("--interface")?);
            }
            Some((role, args)) if role == "link-state" => {
                let options = Options::parse("network link-state", args, &[("--interface", Kind::Text)])?;
                return crate::network_health::run_link_state(options.text("--interface")?);
            }
            Some((role, args)) if role == "interface-assignment" => {
                let options = Options::parse("network interface-assignment", args, &[("--interface", Kind::Text)])?;
                return crate::network_health::run_interface_assignment(options.text("--interface")?);
            }
            Some((role, args)) if role == "carrier-directions" => {
                let options = Options::parse("network carrier-directions", args, &[("--interface", Kind::Text)])?;
                return crate::network_health::run_carrier_directions(options.text("--interface")?);
            }
            Some((role, args)) if role == "health" => {
                let options = Options::parse("network health", args, NETWORK_HEALTH_OPTIONS)?;
                return crate::network_health::run(
                    options.text("--interface")?,
                    options.number("--sample-ms"),
                );
            }

            Some((role, args)) if role == "driver" => {
                let options =
                    Options::parse("network driver", args, &[("--interface", Kind::Text)])?;
                return crate::network_health::run_driver(options.text("--interface")?);
            }
            Some((role, args)) if role == "pci-device" => {
                let options =
                    Options::parse("network pci-device", args, &[("--interface", Kind::Text)])?;
                return crate::network_health::run_pci_device(options.text("--interface")?);
            }
            Some((role, args)) if role == "driver-info" => {
                let opts = Options::parse("network driver-info", args, &[("--interface", Kind::Text)])?;
                return crate::network_driver_live::run(opts.text("--interface")?);
            }
            Some((role, args)) if role == "driver-info-decode" => {
                Options::parse("network driver-info-decode", args, &[])?;
                return crate::network_driver_capture::run();
            }
            Some((role, args)) if role == "queue-steering" => {
                let options = Options::parse("network queue-steering", args,
                    &[("--interface", Kind::Text), ("--queue", Kind::Text)])?;
                return crate::network_health::run_queue_steering(options.text("--interface")?, options.text("--queue")?);
            }
            Some((role, args)) if role == "queues" => {
                let options =
                    Options::parse("network queues", args, &[("--interface", Kind::Text)])?;
                return crate::network_health::run_queues(options.text("--interface")?);
            }
            Some((role, args)) if matches!(role.as_str(), "peer-server" | "peer-client") => {
                if help_requested(args) {
                    help()?;
                    return Ok(());
                }
                return run_peer(role == "peer-server", args);
            }
            _ => (NETWORK_OPTIONS, Subject::NetworkLoopback),
        },
        "uart" => (UART_OPTIONS, Subject::Uart),
        "usb" => (USB_OPTIONS, Subject::Usb),
        "can" => {
            if help_requested(args) {
                help()?;
                return Ok(());
            }
            return run_can(args);
        }
        "pcie" => {
            if help_requested(args) {
                help()?;
                return Ok(());
            }
            return run_pcie(args);
        }
        "iio" => (IIO_OPTIONS, Subject::Iio),
        "camera" => (CAMERA_OPTIONS, Subject::Camera),
        "hdmi" => {
            if help_requested(args) {
                help()?;
                return Ok(());
            }
            return run_hdmi(args);
        }
        "i2c" => (I2C_OPTIONS, Subject::I2c),
        "spi" => (SPI_OPTIONS, Subject::Spi),
        "gpio" => (GPIO_OPTIONS, Subject::GpioSysfs),
        "stress" => {
            if help_requested(args) {
                help()?;
                return Ok(());
            }
            return match args.split_first() {
                Some((auto, args)) if auto == "auto" && help_requested(args) => {
                    help()?;
                    Ok(())
                }
                Some((auto, args)) if auto == "auto" => stress::run(parse_stress(args)?),
                _ => Err("expected 'stress auto'. See --help.".into()),
            };
        }
        _ => return Err(format!("unknown command '{command}'. See --help.")),
    };
    if help_requested(args) {
        help()?;
        return Ok(());
    }
    let options = Options::parse(command, args, spec)?;
    identify(subject);
    match command.as_str() {
        "cpu" => cpu::run(options.duration(DEFAULT_DURATION_MS), None),
        "ram" => ram::run(
            options.duration(DEFAULT_DURATION_MS),
            options
                .number("--buffer-kib")
                .unwrap_or(ram::DEFAULT_BUFFER_KIB),
            None,
        ),
        "storage" => {
            let directory = options.path("--dir").ok_or("storage requires '--dir'")?;
            let mib = options
                .number("--size-mib")
                .ok_or("storage requires '--size-mib'")?;
            let directory = storage::directory(directory)?;
            storage::run(
                &directory,
                mib * MIB,
                options.flag("--sync"),
                Deadline::after(options.timeout(storage::DEFAULT_TIMEOUT_MS)),
            )
        }
        "network" => network::run(
            options.number("--size-mib").unwrap_or(network::DEFAULT_MIB) * MIB,
            Deadline::after(options.timeout(network::DEFAULT_TIMEOUT_MS)),
        ),
        "uart" => {
            let device = options.path("--device").ok_or("UART requires '--device'")?;
            if !options.flag("--loopback") {
                return Err("UART requires '--loopback' to acknowledge a dedicated fixture".into());
            }
            uart::run(
                device,
                options.number("--bytes").unwrap_or(uart::DEFAULT_BYTES) as usize,
                Deadline::after(options.timeout(uart::DEFAULT_TIMEOUT_MS)),
            )
        }
        "i2c" => {
            let adapter = options
                .path("--adapter")
                .ok_or("I2C requires '--adapter'")?;
            let address = options
                .number("--address")
                .ok_or("I2C requires '--address'")? as u8;
            if !options.flag("--fixture") {
                return Err(
                    "I2C requires '--fixture' to acknowledge a dedicated read fixture".into(),
                );
            }
            i2c::run(
                adapter,
                address,
                options.number("--read-bytes").unwrap_or(1) as usize,
                options.number("--samples").unwrap_or(i2c::DEFAULT_SAMPLES),
                Deadline::after(options.timeout(i2c::DEFAULT_TIMEOUT_MS)),
            )
        }
        "spi" => {
            let device = options.path("--device").ok_or("SPI requires '--device'")?;
            if !options.flag("--loopback") {
                return Err("SPI requires '--loopback' to acknowledge a dedicated fixture".into());
            }
            spi::run(
                device,
                options.number("--bytes").unwrap_or(spi::DEFAULT_BYTES) as usize,
                Deadline::after(options.timeout(spi::DEFAULT_TIMEOUT_MS)),
            )
        }
        "gpio" => run_gpio(options),
        "camera" => run_camera(options, false),
        "iio" => iio::run(
            options.text("--device")?,
            options.text("--channel")?,
            options.number("--samples").unwrap_or(iio::DEFAULT_SAMPLES),
            Deadline::after(options.timeout(iio::DEFAULT_TIMEOUT_MS)),
        ),

        "usb" => {
            if !options.flag("--loopback") {
                return Err("USB requires '--loopback' to acknowledge a dedicated fixture".into());
            }
            let config = usb::Config {
                device: options.path("--device").ok_or("USB requires '--device'")?,
                interface: options
                    .number("--interface")
                    .ok_or("USB requires '--interface'")? as u32,
                output: usb::endpoint(options.text("--out-endpoint")?, false)?,
                input: usb::endpoint(options.text("--in-endpoint")?, true)?,
                bytes: options.number("--bytes").unwrap_or(usb::DEFAULT_BYTES) as usize,
            };
            usb::run(
                &config,
                Deadline::after(options.timeout(usb::DEFAULT_TIMEOUT_MS)),
            )
        }

        _ => unreachable!(),
    }
}

fn run_pcie(args: &[String]) -> Result<(), String> {
    let (command, args) = args.split_first().ok_or(
        "expected 'pcie link', 'pcie irqs', 'pcie iommu', 'pcie locality', 'pcie sriov', 'pcie reset-methods', 'pcie aspm-policy', 'pcie power-state', 'pcie d3cold-policy', 'pcie runtime-pm', 'pcie runtime-pm-window', 'pcie health', or 'pcie throughput'",
    )?;
    if help_requested(args) {
        help()?;
        return Ok(());
    }
    match command.as_str() {
        "link" => {
            let options = Options::parse("pcie link", args, PCIE_LINK_OPTIONS)?;
            identify(Subject::PcieLink);
            pcie::link(options.text("--device")?)
        }
        "iommu" => {
            let options = Options::parse("pcie iommu", args, PCIE_LINK_OPTIONS)?;
            crate::pcie_iommu::run(options.text("--device")?)
        }
        "irqs" => {
            let options = Options::parse("pcie irqs", args, PCIE_LINK_OPTIONS)?;
            crate::pcie_irqs::run(options.text("--device")?)
        }
        "aspm-policy" => {
            Options::parse("pcie aspm-policy", args, &[])?;
            crate::pcie_aspm::run();
            Ok(())
        }
        "reset-methods" => {
            let options = Options::parse("pcie reset-methods", args, PCIE_LINK_OPTIONS)?;
            crate::pcie_reset_methods::run(options.text("--device")?)
        }
        "d3cold-policy" => {
            let options = Options::parse("pcie d3cold-policy", args, PCIE_LINK_OPTIONS)?;
            crate::pcie_runtime_pm::run_d3cold_policy(options.text("--device")?)
        }
        "power-state" => {
            let options = Options::parse("pcie power-state", args, PCIE_LINK_OPTIONS)?;
            crate::pcie_runtime_pm::run_power_state(options.text("--device")?)
        }
        "runtime-pm" => {
            let options = Options::parse("pcie runtime-pm", args, PCIE_LINK_OPTIONS)?;
            crate::pcie_runtime_pm::run(options.text("--device")?)
        }
        "runtime-pm-window" => {
            let options = Options::parse(
                "pcie runtime-pm-window",
                args,
                &[("--device", Kind::Text), ("--sample-ms", Number(1, crate::pcie_runtime_pm::MAX_SAMPLE_MS))],
            )?;
            crate::pcie_runtime_pm::run_window(
                options.text("--device")?,
                options.number("--sample-ms").ok_or("runtime-pm-window requires --sample-ms")?,
            )
        }
        "sriov" => {
            let options = Options::parse("pcie sriov", args, PCIE_LINK_OPTIONS)?;
            crate::pcie_sriov::run(options.text("--device")?)
        }
        "locality" => {
            let options = Options::parse("pcie locality", args, PCIE_LINK_OPTIONS)?;
            crate::pcie_locality::run(options.text("--device")?)
        }
        "health" => {
            let options = Options::parse("pcie health", args, PCIE_HEALTH_OPTIONS)?;
            let expectation = pcie_health::LinkExpectation::parse(
                options.number("--min-width"),
                options.text("--min-speed-gtps").ok(),
            )?;
            pcie_health::run(
                options.text("--device")?,
                options.number("--sample-ms"),
                expectation,
                options.flag("--save-snapshot"),
            )
        }
        "throughput" => {
            let options = Options::parse("pcie throughput", args, PCIE_THROUGHPUT_OPTIONS)?;
            identify(Subject::PcieThroughput);
            pcie::throughput(options.text("--device")?, options.flag("--fixture"))
        }
        _ => {
            Err("expected 'pcie link', 'pcie irqs', 'pcie iommu', 'pcie locality', 'pcie sriov', 'pcie reset-methods', 'pcie aspm-policy', 'pcie power-state', 'pcie d3cold-policy', 'pcie runtime-pm', 'pcie runtime-pm-window', 'pcie health', or 'pcie throughput'".into())
        }
    }
}

fn run_can(args: &[String]) -> Result<(), String> {
    let (role, args) = args
        .split_first()
        .ok_or("expected 'can send' or 'can receive'")?;
    let sender = match role.as_str() {
        "send" => true,
        "receive" => false,
        _ => return Err("expected 'can send' or 'can receive'".into()),
    };
    if help_requested(args) {
        help()?;
        return Ok(());
    }
    let options = Options::parse("can", args, CAN_OPTIONS)?;
    if !options.flag("--fixture") {
        return Err("CAN requires '--fixture' to acknowledge a dedicated isolated bus".into());
    }
    let config = can::Config {
        interface: can::interface(options.text("--interface")?)?,
        tx: can::identifier(options.text("--tx-id")?)?,
        rx: can::identifier(options.text("--rx-id")?)?,
        session: can::session(options.text("--session")?)?,
        frames: options.number("--frames").unwrap_or(128) as u32,
        fd: options.flag("--fd"),
    };
    if config.tx == config.rx {
        return Err("CAN transmit and receive IDs must be distinct".into());
    }
    identify(if sender {
        Subject::CanSend
    } else {
        Subject::CanReceive
    });
    can::run(&config, sender, Deadline::after(options.timeout(10_000)))
}

fn run_hdmi(args: &[String]) -> Result<(), String> {
    let (command, args) = args
        .split_first()
        .ok_or("expected 'hdmi status', 'hdmi connector', or 'hdmi capture'")?;
    if help_requested(args) {
        help()?;
        return Ok(());
    }
    match command.as_str() {
        "status" => {
            let options = Options::parse("hdmi status", args, HDMI_STATUS_OPTIONS)?;
            identify(Subject::HdmiStatus);
            hdmi::status(options.text("--connector")?)
        }
        "connector" => {
            let options = Options::parse("hdmi connector", args, HDMI_STATUS_OPTIONS)?;
            hdmi::connector(options.text("--connector")?)
        }
        "capture" => run_camera(
            Options::parse("hdmi capture", args, HDMI_CAPTURE_OPTIONS)?,
            true,
        ),
        _ => Err("expected 'hdmi status', 'hdmi connector', or 'hdmi capture'".into()),
    }
}

fn run_camera(options: Options<'_>, hdmi: bool) -> Result<(), String> {
    let device = options
        .path("--device")
        .ok_or("capture requires '--device'")?;
    if hdmi && !options.flag("--fixture") {
        return Err(
            "HDMI capture requires '--fixture' to acknowledge a dedicated capture fixture".into(),
        );
    }
    if hdmi {
        identify(Subject::HdmiCapture);
    }
    camera::run(
        device,
        options.number("--frames").unwrap_or(camera::DEFAULT_FRAMES),
        Deadline::after(options.timeout(camera::DEFAULT_TIMEOUT_MS)),
        hdmi,
    )
}

fn run_peer(server: bool, args: &[String]) -> Result<(), String> {
    let options = Options::parse("network peer", args, PEER_OPTIONS)?;
    let bind = network_peer::address(options.text("--bind")?)?;
    let peer = network_peer::address(options.text("--peer")?)?;
    if bind == peer || bind.is_loopback() != peer.is_loopback() {
        return Err(
            "'--bind' and '--peer' must be distinct and both loopback or both non-loopback".into(),
        );
    }
    let port = options
        .number("--port")
        .ok_or("network peer requires '--port'")? as u16;
    if !server && port == 0 {
        return Err("peer client requires a nonzero '--port'".into());
    }
    let config = network_peer::Config {
        bind,
        peer,
        port,
        session: network_peer::session(options.text("--session")?)?,
        mib: options.number("--size-mib").unwrap_or(8),
        pings: options.number("--pings").unwrap_or(20),
    };
    let deadline = Deadline::after(options.timeout(network_peer::MAX_TIMEOUT_MS));
    if server {
        identify(Subject::NetworkPeerServer);
        network_peer::server(&config, deadline, options.flag("--peer-receipt"))
    } else {
        identify(Subject::NetworkPeerClient);
        network_peer::client(&config, deadline, options.flag("--peer-receipt"))
    }
}

fn run_gpio(options: Options<'_>) -> Result<(), String> {
    let pin = options.number("--pin");
    let chip = options.path("--chip");
    let offset = options.number("--offset");
    let fixture = options.flag("--input-fixture");
    let samples = options.number("--samples").unwrap_or(gpio::DEFAULT_SAMPLES);
    let deadline = Deadline::after(options.timeout(gpio::DEFAULT_TIMEOUT_MS));
    if chip.is_some() || offset.is_some() || fixture {
        if pin.is_some() {
            return Err("'--pin' cannot be combined with GPIO chardev options".into());
        }
        let chip = chip.ok_or("GPIO chardev requires '--chip'")?;
        let offset = offset.ok_or("GPIO chardev requires '--offset'")? as u32;
        if !fixture {
            return Err(
                "GPIO chardev requires '--input-fixture' to acknowledge a spare input".into(),
            );
        }
        identify(Subject::GpioCharacterDevice);
        return gpio_chardev::run(chip, offset, samples, deadline);
    }
    gpio::run(
        pin.ok_or("GPIO requires '--pin' or GPIO chardev options")? as u32,
        samples,
        deadline,
    )
}

#[cfg(test)]
mod tests {
    #[test]
    fn qualification_load_round_trips_through_the_actual_stress_parser() {
        use crate::qualification::planned_load;
        for (profile, expected_secs, expected_kib) in [
            ("quick", 1, 1024),
            ("manufacturing", 30, 4096),
            ("overnight", 14400, 8192),
        ] {
            assert!(planned_load(profile, false).unwrap().is_empty());
            let args = planned_load(profile, true).unwrap();
            assert_eq!(args.len(), 2);
            for (name, seconds, argv) in args {
                assert_eq!(&argv[..2], ["stress", "auto"]);
                let parsed = parse_stress(&argv[2..]).unwrap();
                let selected = parsed
                    .test
                    .expect("default mixed stress is forbidden in qualification");
                assert_eq!(selected.name(), name);
                assert_eq!(seconds, expected_secs);
                assert!(matches!(parsed.schedule, stress::Schedule::Timed(duration)
                    if duration == Duration::from_secs(expected_secs)));
                assert!(parsed.storage.is_none());
                if name == "ram" {
                    assert_eq!(parsed.buffer_kib, expected_kib);
                }
                let without_test =
                    parse_stress(&argv[4..].iter().take(2).cloned().collect::<Vec<_>>()).unwrap();
                assert!(
                    without_test.test.is_none(),
                    "parser default would broaden the workload"
                );
            }
        }
        assert!(planned_load("bring-up", false).unwrap().is_empty());
        assert!(planned_load("bring-up", true).is_err());
    }

    use super::*;

    #[test]
    fn parses_day_and_two_week_targets_without_starting_work() {
        for seconds in [1, 86_400, 1_209_600] {
            let args = ["--duration-secs".into(), seconds.to_string()];
            let plan = parse_stress(&args).expect("valid stress plan");
            assert!(
                matches!(plan.schedule, stress::Schedule::Timed(duration) if duration == Duration::from_secs(seconds))
            );
        }
    }

    #[test]
    fn parses_sustained_defaults_and_maximum_fixed_round_plan() {
        let default = parse_stress(&[]).expect("default stress plan");
        assert_eq!(default.duration, Duration::from_secs(10));
        assert_eq!(default.buffer_kib, 1024);
        assert!(matches!(
            default.schedule,
            stress::Schedule::Rounds { count: 3, timeout } if timeout == Duration::from_secs(60)
        ));

        let max = [
            "--rounds",
            "5",
            "--duration-ms",
            "60000",
            "--timeout-ms",
            "360000",
        ]
        .map(String::from);
        let plan = parse_stress(&max).expect("maximum duration and round count");
        assert_eq!(plan.duration, Duration::from_secs(60));
        assert!(matches!(
            plan.schedule,
            stress::Schedule::Rounds { count: 5, timeout } if timeout == Duration::from_secs(360)
        ));
    }

    #[test]
    fn parses_friendly_durations_without_starting_work() {
        for (input, seconds) in [
            ("1s", 1),
            ("30m", 1800),
            ("12h", 43200),
            ("14d", 1209600),
            ("2w", 1209600),
            ("1209600", 1209600),
        ] {
            let args = ["--duration".into(), input.into()];
            let plan = parse_stress(&args).expect("valid stress duration");
            assert!(
                matches!(plan.schedule, stress::Schedule::Timed(duration) if duration == Duration::from_secs(seconds))
            );
        }
        for input in [
            "0",
            "0h",
            "15d",
            "3w",
            "1.5h",
            "99999999999999999999w",
            "2weeks",
            "",
            "2週",
        ] {
            let args = ["--duration".into(), input.into()];
            assert!(parse_stress(&args).is_err(), "{input}");
        }
    }
}
