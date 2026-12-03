macro_rules! report_line {
    ($($arg:tt)*) => { $crate::report::line(format_args!($($arg)*)) };
}

mod accelerator;
mod accelerator_interfaces;
mod accelerator_telemetry;
mod block_discard_limits;
mod block_queue_cache;
mod block_queue_policy;
mod block_scheduler;
mod block_stats;
mod block_transfer_limits;
mod block_window;
mod block_zoned;
mod camera;
mod can;
mod cli;
mod common;
mod cpu;
mod cpu_availability;
mod cpu_cache;
mod cpu_capacity;
mod cpu_idle;
mod cpu_self_placement;
mod cpu_smt;
mod cpu_topology;
mod cpufreq_policy;
mod edac;
mod gpio;
mod gpio_chardev;
mod hdc2010_capture;
mod hdc2010_iio;
mod hdc2010_iio_calibration;
mod hdmi;
mod hugepage_pool;
mod hwmon;
mod i2c;
mod i2c_adapter;
mod iio;
mod ina3221;
mod inventory;
mod ipmi_inventory;
mod irq_affinity;
mod irq_counts;
mod kernel_module;
mod kernel_taint;
mod linux_poll;
mod linux_socket;
mod mmc_health;
mod network;
mod network_driver_capture;
mod network_driver_live;
mod network_health;
mod network_peer;
mod numa;
mod nvidia_capture;
mod nvme_health;
mod pcie;
mod pcie_aspm;
mod pcie_health;
mod pcie_iommu;
mod pcie_irqs;
mod pcie_locality;
mod pcie_reset_methods;
mod pcie_runtime_pm;
mod pcie_sriov;
mod peripheral;
mod power_supply;
mod pressure;
mod qualification;
mod ram;
mod ras_capture;
mod rdma_port;
mod report;
mod sata_link;
mod spi;
mod storage;
mod stress;
mod sysfs;
mod tegrastats_capture;
mod thermal_cooling;
mod thermal_throttle;
mod thermal_trip;
mod thp_policy;
mod uart;
mod usb;
mod usb_link;
mod vmstat_reclaim;

use std::process::ExitCode;

fn main() -> ExitCode {
    report::begin();
    let result = cli::run();
    match report::finish(&result) {
        Ok(Some(files)) => {
            println!("Report: {}", files.markdown.display());
            println!("Plots: {}", files.pdf.display());
        }
        Ok(None) => {}
        Err(error) => {
            eprintln!("Error: could not write benchmark report under /tmp: {error}");
            if result.is_ok() {
                return ExitCode::FAILURE;
            }
        }
    }
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("Error: {error}");
            ExitCode::FAILURE
        }
    }
}
