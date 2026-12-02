use crate::{pcie_health::json_string, sysfs::open_attribute};
use std::fs;
use std::io::{self, Read};
use std::os::unix::fs::MetadataExt;
use std::path::Path;

fn interface_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 15
        && !matches!(name, "." | "..")
        && name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-' | b'.'))
}

fn reason(e: io::Error) -> &'static str {
    match e.kind() {
        io::ErrorKind::NotFound | io::ErrorKind::Unsupported => "unavailable",
        io::ErrorKind::PermissionDenied => "inaccessible",
        _ if matches!(e.raw_os_error(), Some(22 | 95)) => "unavailable",
        _ => "invalid",
    }
}

fn read_field<T>(
    path: &Path,
    parse: fn(&str) -> Result<T, &'static str>,
) -> Result<T, &'static str> {
    let mut value = String::new();
    open_attribute(path)
        .map_err(reason)?
        .take(65)
        .read_to_string(&mut value)
        .map_err(reason)?;
    if value.len() > 64 {
        return Err("invalid");
    }
    parse(value.trim())
}

fn field_json<T>(result: Result<T, &'static str>, encode: impl FnOnce(T) -> String) -> String {
    match result {
        Ok(v) => format!(r#"{{"status":"observed","value":{}}}"#, encode(v)),
        Err(status) => format!(r#"{{"status":"{status}"}}"#),
    }
}

fn read(path: &Path, format: fn(&str) -> Result<String, &'static str>) -> String {
    field_json(read_field(path, format), |s| s)
}

fn unsigned(s: &str) -> Result<u64, &'static str> {
    if s.is_empty() || !s.bytes().all(|c| c.is_ascii_digit()) {
        return Err("invalid");
    }
    s.parse().map_err(|_| "invalid")
}

fn decimal(s: &str) -> Result<String, &'static str> {
    unsigned(s).map(number_json)
}

fn number_json(v: u64) -> String {
    json_string(&v.to_string())
}

const COUNTER_KEYS: [&str; 9] = [
    "rx_bytes",
    "tx_bytes",
    "rx_errors",
    "tx_errors",
    "rx_dropped",
    "tx_dropped",
    "carrier_changes",
    "rx_crc_errors",
    "rx_missed_errors",
];
type Counters = [Result<u64, &'static str>; COUNTER_KEYS.len()];

fn counter_json(values: &Counters) -> String {
    COUNTER_KEYS
        .into_iter()
        .zip(values)
        .map(|(name, value)| format!(r#""{name}":{}"#, field_json(*value, number_json)))
        .collect::<Vec<_>>()
        .join(",")
}

fn counter_deltas(before: Option<Counters>, after: Option<Counters>, same: bool) -> String {
    let (Some(before), Some(after), true) = (before, after, same) else {
        return r#"{"status":"not_comparable"}"#.to_owned();
    };
    if before
        .iter()
        .zip(&after)
        .any(|(a, b)| matches!((a,b),(Ok(a),Ok(b)) if b<a))
    {
        return r#"{"status":"counter_decreased_or_reset"}"#.to_owned();
    }
    let diffs = std::array::from_fn(|i| match (before[i], after[i]) {
        (Ok(a), Ok(b)) => b.checked_sub(a).ok_or("counter_decreased_or_reset"),
        _ => Err("endpoint_unavailable"),
    });
    let comparable = diffs.iter().filter(|field| field.is_ok()).count();
    let coverage = match comparable {
        0 => "none",
        n if n == COUNTER_KEYS.len() => "complete",
        _ => "partial",
    };
    format!(
        r#"{{"status":"observed_differences","counter_coverage":"{coverage}","comparable_counters":{comparable},"counters":{{{}}}}}"#,
        counter_json(&diffs)
    )
}

fn speed(s: &str) -> Result<String, &'static str> {
    if matches!(s, "-1" | "0" | "4294967295") {
        Err("unavailable")
    } else {
        decimal(s)
    }
}

fn carrier(s: &str) -> Result<String, &'static str> {
    match s {
        "0" => Ok("false".into()),
        "1" => Ok("true".into()),
        _ => Err("invalid"),
    }
}

fn duplex(s: &str) -> Result<String, &'static str> {
    match s {
        "half" | "full" => Ok(json_string(s)),
        "unknown" => Err("unavailable"),
        _ => Err("invalid"),
    }
}

fn operstate(s: &str) -> Result<String, &'static str> {
    match s {
        "unknown" | "notpresent" | "down" | "lowerlayerdown" | "testing" | "dormant" | "up" => {
            Ok(json_string(s))
        }
        _ => Err("invalid"),
    }
}

type InterfaceIdentity = (std::path::PathBuf, u64, u64);
type StatsIdentity = Result<(u64, u64), &'static str>;

fn statistics_identity(path: &Path) -> StatsIdentity {
    match fs::symlink_metadata(path) {
        Ok(m) if m.is_dir() => Ok((m.dev(), m.ino())),
        Ok(_) => Err("invalid"),
        Err(e) => Err(reason(e)),
    }
}

fn identity(index: &Path, devices: &Path, name: &str) -> Result<InterfaceIdentity, &'static str> {
    let item = index.join(name);
    let path = fs::canonicalize(&item).map_err(reason)?;
    if !path.starts_with(devices)
        || path.file_name().and_then(|x| x.to_str()) != Some(name)
        || path
            .parent()
            .and_then(Path::file_name)
            .and_then(|x| x.to_str())
            != Some("net")
    {
        return Err("invalid");
    }
    let m = fs::symlink_metadata(&path).map_err(reason)?;
    if !m.is_dir() {
        return Err("invalid");
    }
    Ok((path, m.dev(), m.ino()))
}

fn driver_link(path: &Path, required: &'static str) -> Result<std::path::PathBuf, &'static str> {
    match fs::symlink_metadata(path) {
        Ok(m) if m.is_symlink() => fs::canonicalize(path).map_err(|e| {
            if e.kind() == io::ErrorKind::NotFound {
                "changed"
            } else {
                reason(e)
            }
        }),
        Ok(_) => Err("invalid"),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Err(required),
        Err(e) => Err(reason(e)),
    }
}

fn driver_report(
    index: &Path,
    devices: &Path,
    buses: &Path,
    modules: &Path,
    name: &str,
) -> Result<String, String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let selector = json_string(name);
    let withheld = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"network_driver_binding","interface":{selector},"status":"{state}"}}"#
        )
    };
    let initial = match identity(index, devices, name) {
        Ok(v) => v,
        Err(state) => return Ok(withheld(state)),
    };
    let observe = || {
        let device = driver_link(&initial.0.join("device"), "no_backing_device")?;
        if !device.starts_with(devices)
            || initial.0.parent().and_then(Path::parent) != Some(device.as_path())
        {
            return Err("invalid");
        }
        let bus = driver_link(&device.join("subsystem"), "unavailable")?;
        if bus.parent() != Some(buses) {
            return Err("invalid");
        }
        let kind = bus.file_name().and_then(|s| s.to_str()).ok_or("invalid")?;
        if !matches!(
            kind,
            "pci" | "platform" | "usb" | "virtio" | "auxiliary" | "sdio"
        ) {
            return Err("unsupported_bus");
        }
        Ok((
            kind.to_string(),
            crate::pcie_health::driver_binding_json(&device, &bus.join("drivers"), modules),
        ))
    };
    let first = observe();
    if identity(index, devices, name).as_ref() != Ok(&initial) || observe() != first {
        return Ok(withheld("changed"));
    }
    match first {
        Ok((bus, binding)) => Ok(format!(
            r#"{{"schema_version":1,"kind":"network_driver_binding","interface":{selector},"status":"observed","bus":{},"driver_binding":{binding}}}"#,
            json_string(&bus)
        )),
        Err(state) => Ok(withheld(state)),
    }
}

pub(crate) fn run_driver(name: &str) -> Result<(), String> {
    println!(
        "{}",
        driver_report(
            Path::new("/sys/class/net"),
            Path::new("/sys/devices"),
            Path::new("/sys/bus"),
            Path::new("/sys/module"),
            name
        )?
    );
    Ok(())
}

fn pci_device_report(
    index: &Path,
    devices: &Path,
    buses: &Path,
    name: &str,
) -> Result<String, String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let selector = json_string(name);
    let withheld = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"network_pci_device","interface":{selector},"status":"{state}"}}"#
        )
    };
    let initial = match identity(index, devices, name) {
        Ok(identity) => identity,
        Err(state) => return Ok(withheld(state)),
    };
    let observe = || {
        let device = driver_link(&initial.0.join("device"), "no_backing_device")?;
        if !device.starts_with(devices)
            || initial.0.parent().and_then(Path::parent) != Some(device.as_path())
        {
            return Err("invalid");
        }
        let bus = driver_link(&device.join("subsystem"), "unavailable")?;
        if bus.parent() != Some(buses) {
            return Err("invalid");
        }
        if bus != buses.join("pci") {
            return Err("not_pci");
        }
        let basename = device
            .file_name()
            .and_then(|s| s.to_str())
            .ok_or("invalid")?;
        let key = crate::pcie::bdf(basename).map_err(|_| "invalid")?;
        if basename != key {
            return Err("invalid");
        }
        let alias = driver_link(&bus.join("devices").join(&key), "unavailable")?;
        if alias != device {
            return Err("invalid");
        }
        let stat = fs::symlink_metadata(device).map_err(reason)?;
        if !stat.is_dir() {
            return Err("invalid");
        }
        Ok((key, stat.dev(), stat.ino()))
    };
    let first = observe();
    let second = observe();
    if first != second || identity(index, devices, name).as_ref() != Ok(&initial) {
        return Ok(withheld("changed"));
    }
    match first {
        Ok((key, _, _)) => Ok(format!(
            r#"{{"schema_version":1,"kind":"network_pci_device","interface":{selector},"status":"observed","pci_bdf":{}}}"#,
            json_string(&key)
        )),
        Err(state) => Ok(withheld(state)),
    }
}

pub(crate) fn run_pci_device(name: &str) -> Result<(), String> {
    println!(
        "{}",
        pci_device_report(
            Path::new("/sys/class/net"),
            Path::new("/sys/devices"),
            Path::new("/sys/bus"),
            name
        )?
    );
    Ok(())
}

const QUEUE_ENTRIES_LIMIT: usize = 1024;

fn queue_ids(path: &Path) -> Result<(Vec<u32>, Vec<u32>), &'static str> {
    let mut rx = Vec::new();
    let mut tx = Vec::new();
    for (i, entry) in fs::read_dir(path).map_err(reason)?.enumerate() {
        if i >= QUEUE_ENTRIES_LIMIT {
            return Err("limit_exceeded");
        }
        let entry = entry.map_err(reason)?;
        let name = entry.file_name();
        let Some(name) = name.to_str() else {
            return Err("invalid");
        };
        let (list, token) = if let Some(token) = name.strip_prefix("rx-") {
            (&mut rx, token)
        } else if let Some(token) = name.strip_prefix("tx-") {
            (&mut tx, token)
        } else {
            continue;
        };
        if !entry.file_type().map_err(reason)?.is_dir() {
            return Err("invalid");
        }
        let id = token.parse::<u32>().map_err(|_| "invalid")?;
        if token != id.to_string() {
            return Err("invalid");
        }
        list.push(id);
    }
    rx.sort_unstable();
    tx.sort_unstable();
    if rx.is_empty() && tx.is_empty() {
        return Err("unavailable");
    }
    Ok((rx, tx))
}

fn queues_report(index: &Path, devices: &Path, name: &str) -> Result<String, String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let interface = json_string(name);
    let withheld = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"network_queue_topology","interface":{interface},"status":"{state}"}}"#
        )
    };
    let before = match identity(index, devices, name) {
        Ok(v) => v,
        Err(state) => return Ok(withheld(state)),
    };
    let path = before.0.join("queues");
    let dir_before = match statistics_identity(&path) {
        Ok(v) => v,
        Err(state) => return Ok(withheld(state)),
    };
    let scan = queue_ids(&path);
    let corroboration = queue_ids(&path);
    if identity(index, devices, name).as_ref() != Ok(&before)
        || statistics_identity(&path) != Ok(dir_before)
        || scan != corroboration
    {
        return Ok(withheld("changed"));
    }
    match scan {
        Ok((rx, tx)) => Ok(format!(
            r#"{{"schema_version":1,"kind":"network_queue_topology","interface":{interface},"status":"observed","rx_queue_ids":{rx:?},"tx_queue_ids":{tx:?}}}"#
        )),
        Err(state) => Ok(withheld(state)),
    }
}

pub(crate) fn run_queues(name: &str) -> Result<(), String> {
    println!(
        "{}",
        queues_report(Path::new("/sys/class/net"), Path::new("/sys/devices"), name)?
    );
    Ok(())
}

const STEERING_WORDS: usize = 128;

fn steering_bits(value: &str) -> Result<Vec<u32>, &'static str> {
    let mut bits = Vec::new();
    for (word, field) in value.split(',').rev().enumerate() {
        if word >= STEERING_WORDS {
            return Err("limit_exceeded");
        }
        if field.is_empty() || field.len() > 8 || !field.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err("invalid");
        }
        let value = u32::from_str_radix(field, 16).map_err(|_| "invalid")?;
        for offset in 0..32 {
            if value & (1 << offset) != 0 {
                bits.push((word as u32 * 32) + offset);
            }
        }
    }
    Ok(bits)
}

fn steering_field(path: &Path) -> Result<Vec<u32>, &'static str> {
    const MAX_BYTES: usize = STEERING_WORDS * 9 + 1;
    let mut raw = String::new();
    open_attribute(path)
        .map_err(reason)?
        .take((MAX_BYTES + 1) as u64)
        .read_to_string(&mut raw)
        .map_err(reason)?;
    if raw.len() > MAX_BYTES {
        return Err("limit_exceeded");
    }
    steering_bits(raw.trim())
}

fn steering_report(
    index: &Path,
    devices: &Path,
    name: &str,
    queue: &str,
) -> Result<String, String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let (dir, ordinal) = queue.split_once('-').ok_or("expected rx-N or tx-N")?;
    let number = ordinal
        .parse::<u32>()
        .map_err(|_| "expected rx-N or tx-N")?;
    if !matches!(dir, "rx" | "tx") || number.to_string() != ordinal {
        return Err("expected rx-N or tx-N with canonical decimal N".into());
    }
    let interface = json_string(name);
    let render = |result| {
        format!(
            r#"{{"schema_version":1,"kind":"network_queue_steering","interface":{interface},"queue":"{queue}","scope":"explicit_queue_only","result":{result}}}"#
        )
    };
    let withheld = |status| format!(r#"{{"status":"{status}"}}"#);
    let before = match identity(index, devices, name) {
        Ok(value) => value,
        Err(state) => return Ok(render(withheld(state))),
    };
    let queues = before.0.join("queues");
    let outer = match statistics_identity(&queues) {
        Ok(value) => value,
        Err(state) => return Ok(render(withheld(state))),
    };
    let entry = queues.join(queue);
    let queue_id = match statistics_identity(&entry) {
        Ok(value) => value,
        Err(state) => return Ok(render(withheld(state))),
    };
    let field = |key| match steering_field(&entry.join(key)) {
        Ok(value) => format!(r#"{{"status":"observed","indices":{value:?}}}"#),
        Err(state) => withheld(state),
    };
    let fields = if dir == "rx" {
        format!(r#""rps_cpu_indices":{}"#, field("rps_cpus"))
    } else {
        format!(
            r#""xps_cpu_indices":{},"xps_rx_queue_indices":{}"#,
            field("xps_cpus"),
            field("xps_rxqs")
        )
    };
    if identity(index, devices, name).as_ref() != Ok(&before)
        || statistics_identity(&queues) != Ok(outer)
        || statistics_identity(&entry) != Ok(queue_id)
    {
        return Ok(render(withheld("changed")));
    }
    Ok(render(format!(r#"{{"status":"observed",{fields}}}"#)))
}

pub(crate) fn run_queue_steering(name: &str, queue: &str) -> Result<(), String> {
    println!(
        "{}",
        steering_report(
            Path::new("/sys/class/net"),
            Path::new("/sys/devices"),
            name,
            queue
        )?
    );
    Ok(())
}

fn carrier_directions(index: &Path, devices: &Path, name: &str) -> Result<String, String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let name_json = json_string(name);
    let from = || identity(index, devices, name);
    let unavailable = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"network_carrier_directions","interface":{name_json},"status":"{state}"}}"#
        )
    };
    let initial = match from() {
        Ok(value) => value,
        Err(state) => return Ok(unavailable(state)),
    };
    let port = &initial.0;
    let before = read_field(&port.join("ifindex"), unsigned);
    let up = read_field(&port.join("carrier_up_count"), decimal);
    let down = read_field(&port.join("carrier_down_count"), decimal);
    let after = read_field(&port.join("ifindex"), unsigned);
    if from().as_ref() != Ok(&initial) || before != after {
        return Ok(unavailable("changed"));
    }
    if !matches!(before, Ok(number) if number > 0) {
        return Ok(unavailable("identity_unavailable"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"network_carrier_directions","interface":{name_json},"status":"observed","sample_relation":"separate_reads","carrier_up_count":{},"carrier_down_count":{}}}"#,
        field_json(up, |text| text),
        field_json(down, |text| text)
    ))
}

pub(crate) fn run_carrier_directions(name: &str) -> Result<(), String> {
    println!(
        "{}",
        carrier_directions(Path::new("/sys/class/net"), Path::new("/sys/devices"), name)?
    );
    Ok(())
}

fn interface_limits(index: &Path, devices: &Path, name: &str) -> Result<String, String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let name_json = json_string(name);
    let unavailable = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"network_interface_limits","interface":{name_json},"status":"{state}"}}"#
        )
    };
    let initial = match identity(index, devices, name) {
        Ok(value) => value,
        Err(state) => return Ok(unavailable(state)),
    };
    let port = &initial.0;
    let before = read_field(&port.join("ifindex"), unsigned);
    let mtu = read_field(&port.join("mtu"), decimal);
    let queue = read_field(&port.join("tx_queue_len"), decimal);
    let after = read_field(&port.join("ifindex"), unsigned);
    if identity(index, devices, name).as_ref() != Ok(&initial) || before != after {
        return Ok(unavailable("changed"));
    }
    if !matches!(before, Ok(value) if value > 0) {
        return Ok(unavailable("identity_unavailable"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"network_interface_limits","interface":{name_json},"status":"observed","sample_relation":"separate_reads","mtu_bytes":{},"tx_queue_len_packets":{}}}"#,
        field_json(mtu, |value| value),
        field_json(queue, |value| value)
    ))
}

pub(crate) fn run_interface_limits(name: &str) -> Result<(), String> {
    println!(
        "{}",
        interface_limits(Path::new("/sys/class/net"), Path::new("/sys/devices"), name)?
    );
    Ok(())
}

fn name_assignment(input: &str) -> Result<&'static str, &'static str> {
    match unsigned(input)? {
        1 => Ok("kernel_enumerated"),
        2 => Ok("kernel_predictable"),
        3 => Ok("userspace_named"),
        4 => Ok("renamed"),
        _ => Err("invalid"),
    }
}

fn address_assignment(input: &str) -> Result<&'static str, &'static str> {
    match unsigned(input)? {
        0 => Ok("permanent"),
        1 => Ok("random"),
        2 => Ok("inherited_from_device"),
        3 => Ok("explicitly_set"),
        _ => Err("invalid"),
    }
}

fn interface_assignment(index: &Path, devices: &Path, name: &str) -> Result<String, String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let name_json = json_string(name);
    let unavailable = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"network_interface_assignment","interface":{name_json},"status":"{state}"}}"#
        )
    };
    let initial = match identity(index, devices, name) {
        Ok(value) => value,
        Err(state) => return Ok(unavailable(state)),
    };
    let port = &initial.0;
    let before = read_field(&port.join("ifindex"), unsigned);
    let name_kind = read_field(&port.join("name_assign_type"), name_assignment);
    let address_kind = read_field(&port.join("addr_assign_type"), address_assignment);
    let after = read_field(&port.join("ifindex"), unsigned);
    if identity(index, devices, name).as_ref() != Ok(&initial) || before != after {
        return Ok(unavailable("changed"));
    }
    if !matches!(before, Ok(value) if value > 0) {
        return Ok(unavailable("identity_unavailable"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"network_interface_assignment","interface":{name_json},"status":"observed","sample_relation":"separate_reads","name_assignment":{},"address_assignment":{}}}"#,
        field_json(name_kind, json_string),
        field_json(address_kind, json_string)
    ))
}

pub(crate) fn run_interface_assignment(name: &str) -> Result<(), String> {
    println!(
        "{}",
        interface_assignment(Path::new("/sys/class/net"), Path::new("/sys/devices"), name)?
    );
    Ok(())
}

fn link_mode(input: &str) -> Result<&'static str, &'static str> {
    match input {
        "0" => Ok("default"),
        "1" => Ok("dormant"),
        "2" => Ok("testing"),
        _ => Err("invalid"),
    }
}

fn link_state(index: &Path, devices: &Path, name: &str) -> Result<String, String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let name_json = json_string(name);
    let withheld = |state| {
        format!(
            r#"{{"schema_version":1,"kind":"network_link_state","interface":{name_json},"status":"{state}"}}"#
        )
    };
    let initial = match identity(index, devices, name) {
        Ok(value) => value,
        Err(state) => return Ok(withheld(state)),
    };
    let port = &initial.0;
    let before = read_field(&port.join("ifindex"), unsigned);
    let carrier_state = read(&port.join("carrier"), carrier);
    let dormant = read(&port.join("dormant"), carrier);
    let testing = read(&port.join("testing"), carrier);
    let mode = field_json(read_field(&port.join("link_mode"), link_mode), json_string);
    let operational = read(&port.join("operstate"), operstate);
    let after = read_field(&port.join("ifindex"), unsigned);
    if identity(index, devices, name).as_ref() != Ok(&initial) || before != after {
        return Ok(withheld("changed"));
    }
    if !matches!(before, Ok(value) if value > 0) {
        return Ok(withheld("identity_unavailable"));
    }
    Ok(format!(
        r#"{{"schema_version":1,"kind":"network_link_state","interface":{name_json},"status":"observed","sample_relation":"separate_reads","carrier":{carrier_state},"driver_dormant":{dormant},"driver_testing":{testing},"link_mode":{mode},"operstate":{operational}}}"#
    ))
}

pub(crate) fn run_link_state(name: &str) -> Result<(), String> {
    println!(
        "{}",
        link_state(Path::new("/sys/class/net"), Path::new("/sys/devices"), name)?
    );
    Ok(())
}

fn report(index: &Path, devices: &Path, name: &str) -> Result<String, String> {
    observe(index, devices, name).map(|(json, _)| json)
}
fn observe(index: &Path, devices: &Path, name: &str) -> Result<(String, Option<Counters>), String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let identity = || identity(index, devices, name);
    let withheld = |status| {
        format!(
            r#"{{"schema_version":1,"interface":{},"status":"{status}"}}"#,
            json_string(name)
        )
    };
    let initial = match identity() {
        Ok(v) => v,
        Err(status) => return Ok((withheld(status), None)),
    };
    let path = &initial.0;
    let speed = read(&path.join("speed"), speed);
    let carrier = read(&path.join("carrier"), carrier);
    let duplex = read(&path.join("duplex"), duplex);
    let operstate = read(&path.join("operstate"), operstate);
    let stats = path.join("statistics");
    let stats_identity = || statistics_identity(&stats);
    let previous_stats = stats_identity();
    let counters = COUNTER_KEYS.map(|key| {
        if key == "carrier_changes" {
            read_field(&path.join(key), unsigned)
        } else {
            previous_stats.and_then(|_| read_field(&stats.join(key), unsigned))
        }
    });
    if identity().ok().as_ref() != Some(&initial) || stats_identity() != previous_stats {
        return Ok((withheld("changed"), None));
    }
    Ok((
        format!(
            r#"{{"schema_version":1,"interface":{},"status":"observed","carrier":{carrier},"speed_mbps":{speed},"duplex":{duplex},"operstate":{operstate},"counters":{{{}}}}}"#,
            json_string(name),
            counter_json(&counters)
        ),
        Some(counters),
    ))
}

pub(crate) const MAX_SAMPLE_MS: u64 = 60_000;

fn read_id(path: &Path) -> Option<String> {
    let mut s = String::new();
    open_attribute(path)
        .ok()?
        .take(65)
        .read_to_string(&mut s)
        .ok()?;
    if s.len() > 64 {
        return None;
    }
    Some(s.trim().to_owned())
}

fn boot_id(path: &Path) -> Option<String> {
    let value = read_id(path)?;
    (value.len() == 36
        && value.bytes().enumerate().all(|(i, b)| {
            if matches!(i, 8 | 13 | 18 | 23) {
                b == b'-'
            } else {
                b.is_ascii_hexdigit()
            }
        }))
    .then_some(value)
}

type CounterSampleKey = (InterfaceIdentity, u32, String, StatsIdentity);
type CounterSnapshot = (String, Option<Counters>, Option<CounterSampleKey>);

fn sample_key(index: &Path, devices: &Path, boot: &Path, name: &str) -> Option<CounterSampleKey> {
    let first = identity(index, devices, name).ok()?;
    let id = read_id(&first.0.join("ifindex"))?.parse::<u32>().ok()?;
    if id == 0 || identity(index, devices, name).ok().as_ref() != Some(&first) {
        return None;
    }
    let stats = statistics_identity(&first.0.join("statistics"));
    Some((first, id, boot_id(boot)?, stats))
}

fn capture(
    index: &Path,
    devices: &Path,
    boot: &Path,
    name: &str,
) -> Result<CounterSnapshot, String> {
    let before = sample_key(index, devices, boot, name);
    let (observation, counters) = observe(index, devices, name)?;
    let after = sample_key(index, devices, boot, name);
    Ok((
        observation,
        counters,
        if counters.is_some() && before == after {
            after
        } else {
            None
        },
    ))
}

pub(crate) fn snapshot(name: &str) -> Result<String, String> {
    report(Path::new("/sys/class/net"), Path::new("/sys/devices"), name)
}

pub(crate) fn render(name: &str, sample_ms: Option<u64>) -> Result<String, String> {
    if !interface_name(name) {
        return Err("expected a Linux interface name of 1 to 15 safe characters".into());
    }
    let paths = (
        Path::new("/sys/class/net"),
        Path::new("/sys/devices"),
        Path::new("/proc/sys/kernel/random/boot_id"),
    );
    let Some(wait) = sample_ms else {
        return snapshot(name);
    };
    if !(1..=MAX_SAMPLE_MS).contains(&wait) {
        return Err("sample-ms must be between 1 and 60000".into());
    }
    let start = std::time::Instant::now();
    let (a, ca, first) = capture(paths.0, paths.1, paths.2, name)?;
    std::thread::sleep(std::time::Duration::from_millis(wait));
    let elapsed = start.elapsed().as_millis();
    let (b, cb, second) = capture(paths.0, paths.1, paths.2, name)?;
    let continuity = match (first, second) {
        (Some(k), Some(j)) if k == j => "same_identity_observed",
        (Some(_), Some(_)) => "identity_changed",
        _ => "unknown",
    };
    let delta = counter_deltas(ca, cb, continuity == "same_identity_observed");
    Ok(format!(
        r#"{{"schema_version":1,"mode":"two_passive_snapshots","requested_wait_ms":{wait},"sample_start_interval_ms":{elapsed},"continuity":"{continuity}","before":{a},"after":{b},"delta":{delta}}}"#
    ))
}

pub(crate) fn run(name: &str, sample_ms: Option<u64>) -> Result<(), String> {
    println!("{}", render(name, sample_ms)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn link_state_keeps_driver_flags_and_policy_separate() {
        use std::os::unix::fs::symlink;
        let root = std::env::temp_dir().join(format!("eld-net-link-state-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let nic = devices.join("fixture/net/nic0");
        fs::create_dir_all(&index).unwrap();
        fs::create_dir_all(&nic).unwrap();
        symlink(&nic, index.join("nic0")).unwrap();
        for (field, data) in [
            ("ifindex", "7\n"),
            ("carrier", "1\n"),
            ("dormant", "0\n"),
            ("link_mode", "1\n"),
            ("operstate", "dormant\n"),
        ] {
            fs::write(nic.join(field), data).unwrap();
        }
        let report = link_state(&index, &devices, "nic0").unwrap();
        assert!(report.contains(r#""carrier":{"status":"observed","value":true}"#));
        assert!(report.contains(r#""driver_dormant":{"status":"observed","value":false}"#));
        assert!(report.contains(r#""driver_testing":{"status":"unavailable"}"#));
        assert!(report.contains(r#""link_mode":{"status":"observed","value":"dormant"}"#));
        assert!(report.contains(r#""operstate":{"status":"observed","value":"dormant"}"#));
        assert_eq!(link_mode("2"), Ok("testing"));
        assert_eq!(link_mode("3"), Err("invalid"));
        fs::remove_file(nic.join("ifindex")).unwrap();
        let unbound = link_state(&index, &devices, "nic0").unwrap();
        assert!(unbound.contains(r#""status":"identity_unavailable""#));
        assert!(!unbound.contains("driver_dormant"));
        assert!(link_state(&index, &devices, "../nic0").is_err());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn interface_assignment_codes_are_bounded_and_distinct() {
        assert_eq!(name_assignment("0"), Err("invalid"));
        assert_eq!(name_assignment("1"), Ok("kernel_enumerated"));
        assert_eq!(name_assignment("2"), Ok("kernel_predictable"));
        assert_eq!(name_assignment("3"), Ok("userspace_named"));
        assert_eq!(name_assignment("4"), Ok("renamed"));
        assert_eq!(name_assignment("5"), Err("invalid"));
        assert_eq!(address_assignment("0"), Ok("permanent"));
        assert_eq!(address_assignment("1"), Ok("random"));
        assert_eq!(address_assignment("2"), Ok("inherited_from_device"));
        assert_eq!(address_assignment("3"), Ok("explicitly_set"));
        assert_eq!(address_assignment("4"), Err("invalid"));
        assert_eq!(address_assignment("address"), Err("invalid"));
    }

    #[test]
    fn interface_assignment_reads_only_two_codes_with_stable_identity() {
        use std::os::unix::fs::symlink;
        let root =
            std::env::temp_dir().join(format!("eld-net-iface-assignment-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let nic = devices.join("fixture/net/nic0");
        fs::create_dir_all(&nic).unwrap();
        fs::create_dir_all(&index).unwrap();
        symlink(&nic, index.join("nic0")).unwrap();
        let run = || interface_assignment(&index, &devices, "nic0").unwrap();
        assert!(run().contains(r#""status":"identity_unavailable""#));
        fs::write(nic.join("ifindex"), "21\n").unwrap();
        fs::write(nic.join("name_assign_type"), "2\n").unwrap();
        fs::write(nic.join("address"), "SYNTHETIC-PRIVATE-ADDRESS\n").unwrap();
        assert!(run()
            .contains(r#""name_assignment":{"status":"observed","value":"kernel_predictable"}"#));
        assert!(run().contains(r#""address_assignment":{"status":"unavailable"}"#));
        fs::write(nic.join("addr_assign_type"), "0\n").unwrap();
        assert!(run().contains(r#""address_assignment":{"status":"observed","value":"permanent"}"#));
        fs::write(nic.join("name_assign_type"), "0\n").unwrap();
        assert!(run().contains(r#""name_assignment":{"status":"invalid"}"#));
        assert!(!run().contains("SYNTHETIC-PRIVATE-ADDRESS"));
        assert!(interface_assignment(&index, &devices, "../nic0").is_err());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn interface_limits_distinguish_missing_queue_and_configured_zero() {
        use std::os::unix::fs::symlink;
        let root =
            std::env::temp_dir().join(format!("eld-net-iface-limits-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let nic = devices.join("fixture/net/nic0");
        fs::create_dir_all(&nic).unwrap();
        fs::create_dir_all(&index).unwrap();
        symlink(&nic, index.join("nic0")).unwrap();
        let run = || interface_limits(&index, &devices, "nic0").unwrap();
        assert!(run().contains(r#""status":"identity_unavailable""#));
        fs::write(nic.join("ifindex"), "21\n").unwrap();
        fs::write(nic.join("mtu"), "1500\n").unwrap();
        assert!(run().contains(r#""mtu_bytes":{"status":"observed","value":"1500"}"#));
        assert!(run().contains(r#""tx_queue_len_packets":{"status":"unavailable"}"#));
        fs::write(nic.join("tx_queue_len"), "0\n").unwrap();
        assert!(run().contains(r#""tx_queue_len_packets":{"status":"observed","value":"0"}"#));
        fs::write(nic.join("mtu"), "not-a-number\n").unwrap();
        assert!(run().contains(r#""mtu_bytes":{"status":"invalid"}"#));
        assert!(interface_limits(&index, &devices, "../nic0").is_err());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn carrier_directions_withhold_missing_counters_and_reject_aliases() {
        use std::os::unix::fs::symlink;
        let root =
            std::env::temp_dir().join(format!("eld-net-carrier-directions-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let nic = devices.join("fixture/net/nic0");
        fs::create_dir_all(&nic).unwrap();
        fs::create_dir_all(&index).unwrap();
        symlink(&nic, index.join("nic0")).unwrap();
        let run = || carrier_directions(&index, &devices, "nic0").unwrap();
        assert!(run().contains(r#""status":"identity_unavailable""#));
        fs::write(nic.join("ifindex"), "21\n").unwrap();
        fs::write(nic.join("carrier_up_count"), "0\n").unwrap();
        assert!(run().contains(r#""carrier_up_count":{"status":"observed","value":"0"}"#));
        assert!(run().contains(r#""carrier_down_count":{"status":"unavailable"}"#));
        fs::write(nic.join("carrier_down_count"), "9\n").unwrap();
        assert!(run().contains(r#""carrier_down_count":{"status":"observed","value":"9"}"#));
        assert!(carrier_directions(&index, &devices, "../nic0").is_err());
        fs::remove_file(index.join("nic0")).unwrap();
        symlink(&index, index.join("nic0")).unwrap();
        assert!(run().contains(r#""status":"invalid""#));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn driver_binding_requires_the_selected_network_devices_real_backing_bus() {
        use std::os::unix::fs::symlink;
        let root = std::env::temp_dir().join(format!("eld-net-driver-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let buses = root.join("buses");
        let modules = root.join("modules");
        let d = devices.join("example");
        let n = d.join("net/nic0");
        let bus = buses.join("platform");
        let driver = bus.join("drivers/fixture_nic");
        fs::create_dir_all(&n).unwrap();
        fs::create_dir_all(&index).unwrap();
        fs::create_dir_all(&driver).unwrap();
        fs::create_dir_all(modules.join("fixture_module")).unwrap();
        symlink(&n, index.join("nic0")).unwrap();
        let read = || driver_report(&index, &devices, &buses, &modules, "nic0").unwrap();
        assert!(read().contains(r#""status":"no_backing_device""#));
        symlink(&d, n.join("device")).unwrap();
        symlink(&bus, d.join("subsystem")).unwrap();
        assert!(read().contains(r#""driver_binding":{"status":"unbound"}"#));
        symlink(&driver, d.join("driver")).unwrap();
        symlink(modules.join("fixture_module"), driver.join("module")).unwrap();
        assert!(read().contains(
            r#""bus":"platform","driver_binding":{"status":"bound","driver":"fixture_nic""#
        ));
        fs::remove_file(n.join("device")).unwrap();
        symlink(&devices, n.join("device")).unwrap();
        assert!(read().contains(r#""status":"invalid""#));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn pci_nic_requires_subsystem_and_canonical_alias_to_same_device() {
        use std::os::unix::fs::symlink;
        let root = std::env::temp_dir().join(format!("eld-net-pci-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let buses = root.join("buses");
        let pci = buses.join("pci");
        let platform = buses.join("platform");
        let key = "0000:03:1f.7";
        let d = devices.join(key);
        let n = d.join("net/nic0");
        let alias = pci.join("devices").join(key);
        fs::create_dir_all(&n).unwrap();
        fs::create_dir_all(&index).unwrap();
        fs::create_dir_all(pci.join("devices")).unwrap();
        fs::create_dir_all(&platform).unwrap();
        symlink(&n, index.join("nic0")).unwrap();
        let read = || pci_device_report(&index, &devices, &buses, "nic0").unwrap();
        assert!(read().contains(r#""status":"no_backing_device""#));
        symlink(&d, n.join("device")).unwrap();
        symlink(&platform, d.join("subsystem")).unwrap();
        assert!(read().contains(r#""status":"not_pci""#));
        fs::remove_file(d.join("subsystem")).unwrap();
        symlink(&pci, d.join("subsystem")).unwrap();
        assert!(read().contains(r#""status":"unavailable""#));
        symlink(&devices, &alias).unwrap();
        assert!(read().contains(r#""status":"invalid""#));
        fs::remove_file(&alias).unwrap();
        symlink(&d, &alias).unwrap();
        assert!(read().contains(r#""status":"observed","pci_bdf":"0000:03:1f.7""#));
        assert!(!read().contains(root.to_str().unwrap()));
        assert!(pci_device_report(&index, &devices, &buses, "../nic0").is_err());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn queue_steering_masks_preserve_high_words_zero_and_distinct_index_spaces() {
        assert_eq!(steering_bits("00000001,00000003"), Ok(vec![0, 1, 32]));
        assert_eq!(steering_bits("00000000,00000000"), Ok(vec![]));
        assert_eq!(steering_bits("80000000,00000000"), Ok(vec![63]));
        for malformed in ["", "00000000,", "0x01", "g", "123456789", "1, 1"] {
            assert_eq!(steering_bits(malformed), Err("invalid"));
        }
        assert_eq!(
            steering_bits(&("0,".repeat(STEERING_WORDS) + "0")),
            Err("limit_exceeded")
        );
    }

    #[test]
    fn selected_queue_snapshot_sorts_and_rejects_an_aliased_queue() {
        use std::os::unix::fs::symlink;
        let root = std::env::temp_dir().join(format!("eld-net-queues-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let interface = devices.join("test/net/nic0");
        let queue = interface.join("queues");
        fs::create_dir_all(&index).unwrap();
        fs::create_dir_all(&queue).unwrap();
        symlink(&interface, index.join("nic0")).unwrap();
        let report = || queues_report(&index, &devices, "nic0").unwrap();
        assert!(report().contains(r#""status":"unavailable""#));
        for name in ["tx-8", "rx-12", "rx-2"] {
            fs::create_dir(queue.join(name)).unwrap();
        }
        let observed = report();
        assert!(observed.contains(r#""rx_queue_ids":[2, 12],"tx_queue_ids":[8]"#));
        symlink(queue.join("rx-2"), queue.join("rx-3")).unwrap();
        assert!(report().contains(r#""status":"invalid""#));
        assert!(queues_report(&index, &devices, "../nic0").is_err());
        fs::remove_dir_all(root).unwrap();
    }

    use std::os::unix::fs::symlink;

    #[test]
    fn counter_diffs_preserve_intervening_link_changes_and_refuse_resets() {
        let mut a = [Err("unavailable"); COUNTER_KEYS.len()];
        let mut b = a;
        a[0] = Ok(20);
        b[0] = Ok(20);
        a[6] = Ok(9);
        b[6] = Ok(11);
        a[7] = Ok(7);
        b[7] = Ok(9);
        let delta = counter_deltas(Some(a), Some(b), true);
        assert!(delta.contains(r#""carrier_changes":{"status":"observed","value":"2"}"#));
        assert!(delta.contains(r#""rx_crc_errors":{"status":"observed","value":"2"}"#));
        assert!(delta.contains(r#""rx_missed_errors":{"status":"endpoint_unavailable"}"#));
        assert!(delta.contains(r#""rx_bytes":{"status":"observed","value":"0"}"#));
        assert!(delta.contains(r#""tx_bytes":{"status":"endpoint_unavailable"}"#));
        assert!(delta.contains(r#""counter_coverage":"partial","comparable_counters":3"#));
        assert_eq!(carrier("1"), Ok("true".into()));
        b[0] = Ok(5);
        assert_eq!(
            counter_deltas(Some(a), Some(b), true),
            r#"{"status":"counter_decreased_or_reset"}"#
        );
        assert_eq!(
            counter_deltas(Some(a), Some(b), false),
            r#"{"status":"not_comparable"}"#
        );
    }

    #[test]
    fn counter_coverage_distinguishes_no_data_from_measured_zero() {
        let none = [Err("unavailable"); COUNTER_KEYS.len()];
        let zero = [Ok(0); COUNTER_KEYS.len()];
        let empty = counter_deltas(Some(none), Some(none), true);
        assert!(empty.contains(r#""counter_coverage":"none","comparable_counters":0"#));
        assert!(!empty.contains(r#""value":"0""#));
        let all = counter_deltas(Some(zero), Some(zero), true);
        assert!(all.contains(r#""counter_coverage":"complete","comparable_counters":9"#));
        assert!(all.contains(r#""rx_errors":{"status":"observed","value":"0"}"#));
    }

    #[test]
    fn explicit_link_fixture_preserves_zero_and_unknown_link_speed() {
        let root = std::env::temp_dir().join(format!("eld-net-health-{}", std::process::id()));
        let index = root.join("index");
        let devices = root.join("devices");
        let link = devices.join("virtual/net/eth0");
        fs::create_dir_all(link.join("statistics")).unwrap();
        fs::create_dir(&index).unwrap();
        symlink(&link, index.join("eth0")).unwrap();
        fs::write(link.join("carrier"), "0\n").unwrap();
        fs::write(link.join("speed"), "-1\n").unwrap();
        fs::write(link.join("duplex"), "unknown\n").unwrap();
        fs::write(link.join("operstate"), "lowerlayerdown\n").unwrap();
        fs::write(link.join("statistics/rx_crc_errors"), "21\n").unwrap();
        fs::write(link.join("statistics/rx_missed_errors"), "0\n").unwrap();
        fs::write(link.join("statistics/rx_errors"), "0\n").unwrap();
        fs::write(link.join("statistics/tx_errors"), "18446744073709551615\n").unwrap();
        let result = report(&index, &devices, "eth0").unwrap();
        assert!(result.contains(
            r#""carrier":{"status":"observed","value":false},"speed_mbps":{"status":"unavailable"}"#
        ));
        assert!(result.contains(r#""rx_errors":{"status":"observed","value":"0"},"tx_errors":{"status":"observed","value":"18446744073709551615"}"#));
        assert!(result.contains(r#""operstate":{"status":"observed","value":"lowerlayerdown"}"#));
        assert!(result.contains(r#""rx_crc_errors":{"status":"observed","value":"21"}"#));
        assert!(result.contains(r#""rx_missed_errors":{"status":"observed","value":"0"}"#));
        assert_eq!(operstate("unknown"), Ok(json_string("unknown")));
        assert_eq!(operstate("whatever"), Err("invalid"));
        assert!(result.contains(r#""rx_dropped":{"status":"unavailable"}"#));
        assert!(report(&index, &devices, "../eth0").is_err());
        let boot = root.join("boot");
        fs::write(&boot, "11111111-1111-4111-8111-111111111111\n").unwrap();
        assert!(sample_key(&index, &devices, &boot, "eth0").is_none());
        fs::write(link.join("ifindex"), "2\n").unwrap();
        let first = sample_key(&index, &devices, &boot, "eth0").unwrap();
        fs::write(link.join("ifindex"), "3\n").unwrap();
        let second = sample_key(&index, &devices, &boot, "eth0").unwrap();
        assert_ne!(first, second);
        // Keep the old inode alive while creating an alternate statistics directory.
        fs::rename(link.join("statistics"), link.join("saved-statistics")).unwrap();
        fs::create_dir(link.join("statistics")).unwrap();
        let replaced_stats = sample_key(&index, &devices, &boot, "eth0").unwrap();
        assert_ne!(second, replaced_stats);
        fs::write(&boot, "malformed\n").unwrap();
        assert!(sample_key(&index, &devices, &boot, "eth0").is_none());
        symlink(&link, index.join("eth1")).unwrap();
        assert!(report(&index, &devices, "eth1")
            .unwrap()
            .contains(r#""status":"invalid""#));
        fs::remove_dir_all(root).unwrap();
    }
}
