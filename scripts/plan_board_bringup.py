#!/usr/bin/env python3
"""Compose a passive bring-up preview using captured Engine capabilities."""
import argparse
import json
import re

from check_cpu_cache import LIMIT as CPU_CACHE_LIMIT
from check_power_supply_state import LIMIT as POWER_SUPPLY_LIMIT, NAME as POWER_SUPPLY_NAME
from check_ipmi_inventory import LIMIT as IPMI_REPORT_LIMIT
from check_thermal_trip import LIMIT as THERMAL_TRIP_LIMIT, ZONE as THERMAL_ZONE
from check_network_driver_live import IFNAME as DRIVER_IFNAME, LIMIT as DRIVER_REPORT_LIMIT
from check_memory_capacity_evidence import MAX_BYTES as MEMORY_CAPACITY_LIMIT
from check_irq_affinity import LIMIT as IRQ_REPORT_LIMIT, MAX_IRQ
from check_irq_counts import LIMIT as IRQ_COUNTS_LIMIT
from check_network_queue_steering import LIMIT as QUEUE_STEERING_LIMIT, queue_selector
from check_pcie_irqs import LIMIT as PCIE_IRQ_REPORT_LIMIT
from check_pcie_iommu import LIMIT as PCIE_IOMMU_REPORT_LIMIT
from check_edac_window import LIMIT as EDAC_WINDOW_LIMIT
from check_vmstat_window import LIMIT as VMSTAT_WINDOW_LIMIT
from check_block_stats_evidence import valid_device as valid_block_device
from check_cpufreq_policy_evidence import valid_policy
from check_cpufreq_stats_evidence import MAX_BYTES as CPUFREQ_STATS_LIMIT
from check_hdmi_connector import NAME as HDMI_CONNECTOR_NAME
from check_hwmon_voltage_evidence import valid_selection as valid_hwmon_zero_based_selection
from check_sata_link_evidence import valid_link as valid_sata_link
from check_thermal_cooling_evidence import valid_device as valid_cooling_device
from check_usb_link_evidence import valid_device as valid_usb_device
from check_passive_rdma_report import CAPTURE_LIMIT as RDMA_REPORT_LIMIT, NAME as RDMA_NAME
from check_hub_evidence import (
    EDAC_CONTROLLER, MMC_CARD, NVME_CONTROLLER, PCI_BDF, check, pcie_expectations, read_selected_json, valid_nic_interface,
)
from plan_hub_passive import (
    plan, supports_pcie_health, supports_pressure_series, supports_thermal_wait,
    valid_pressure_series, valid_thermal_wait,
)


def supports(contracts, key, flag, scope=None):
    row = contracts.get(key)
    return (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
            and row.get("flag") == flag and (scope is None or row.get("scope") == scope))


def preview(capabilities, run_id, evidence_path, expected_pcie=None, edac_controller=None,
            network_interface=None, network_sample_ms=None, nvme_controller=None, mmc_card=None, thermal_sample_ms=None, pcie_health_device=None, pcie_health_sample_ms=None,
            pressure_samples=None, pressure_gap_ms=None, cpufreq_policy=None, kernel_taint=False,
            network_pci_interface=None, accelerator_correlation=False, throttle_cpu=None,
            rdma_device=None, rdma_port=None, thp_policy=False, i2c_bus=None, usb_device=None, cooling_device=None, sata_link=None, block_device=None, voltage_sensor=None, voltage_channel=None, block_queue_device=None, fan_sensor=None, fan_channel=None, power_sensor=None, power_channel=None, temperature_sensor=None, temperature_channel=None, hugetlb_size_kib=None, kernel_module=None, pcie_locality_device=None, hdmi_connector=None, vmstat_window_ms=None, edac_window_controller=None, edac_window_ms=None, irq_affinity_number=None, pcie_irqs_device=None, irq_counts_number=None,
            steering_interface=None, steering_queue=None, pcie_iommu_device=None, cpufreq_stats_policy=None, memory_capacity=False, board_firmware=False, pcie_sriov_device=None, pcie_runtime_pm_device=None,
            pcie_runtime_pm_window_device=None, pcie_runtime_pm_window_ms=None, pcie_reset_methods_device=None, pcie_aspm_policy=False, pci_power_state_device=None, pci_d3cold_policy_device=None, edac_scrub_rate_controller=None, cpu_availability=False, cpu_topology_cpu=None,
            cpu_cache_cpu=None, cpu_cache_index=None, thermal_trip_zone=None, thermal_trip_index=None,
            network_driver_interface=None, ipmi_inventory=False, power_supply=None):
    # Validate requests even when a feature cannot be planned. Do not treat bad
    # values as a harmless skip or infer a hardware target from capabilities.
    if pcie_sriov_device is not None:
        check(type(pcie_sriov_device) is str and PCI_BDF.fullmatch(pcie_sriov_device),
              "invalid selected PCIe SR-IOV BDF")
    if pcie_runtime_pm_device is not None:
        check(type(pcie_runtime_pm_device) is str and PCI_BDF.fullmatch(pcie_runtime_pm_device),
              "invalid selected PCIe runtime power BDF")
    if pcie_reset_methods_device is not None:
        check(type(pcie_reset_methods_device) is str and PCI_BDF.fullmatch(pcie_reset_methods_device),
              "invalid selected PCIe reset-method BDF")
    if pci_power_state_device is not None:
        check(type(pci_power_state_device) is str and PCI_BDF.fullmatch(pci_power_state_device),
              "invalid selected PCI power-state BDF")
    if pci_d3cold_policy_device is not None:
        check(type(pci_d3cold_policy_device) is str and PCI_BDF.fullmatch(pci_d3cold_policy_device),
              "invalid selected PCI D3cold policy BDF")
    runtime_pm_window_requested = pcie_runtime_pm_window_device is not None or pcie_runtime_pm_window_ms is not None
    if runtime_pm_window_requested:
        check(type(pcie_runtime_pm_window_device) is str and PCI_BDF.fullmatch(pcie_runtime_pm_window_device)
              and type(pcie_runtime_pm_window_ms) is int and 1 <= pcie_runtime_pm_window_ms <= 2000,
              "expected explicit PCIe runtime-PM window BDF and sample delay from 1 to 2000 ms")
    steering_requested = steering_interface is not None or steering_queue is not None
    if steering_requested:
        check(valid_nic_interface(steering_interface) and queue_selector(steering_queue) is not None,
              "provide a valid network interface and one explicit RX or TX queue")
    if pcie_iommu_device is not None:
        check(type(pcie_iommu_device) is str and PCI_BDF.fullmatch(pcie_iommu_device),
              "invalid selected PCI IOMMU function")
    if pcie_irqs_device is not None:
        check(type(pcie_irqs_device) is str and PCI_BDF.fullmatch(pcie_irqs_device),
              "invalid requested PCI IRQ function")
    if irq_counts_number is not None:
        check(type(irq_counts_number) is int and 0 <= irq_counts_number <= MAX_IRQ,
              "invalid requested IRQ count selector")
    if irq_affinity_number is not None:
        check(type(irq_affinity_number) is int and 0 <= irq_affinity_number <= MAX_IRQ,
              "invalid requested IRQ")
    if vmstat_window_ms is not None:
        check(type(vmstat_window_ms) is int and 1 <= vmstat_window_ms <= 2000,
              "invalid requested VM counter window")
    if expected_pcie is not None:
        pcie_expectations(expected_pcie)
    if power_supply is not None:
        check(type(power_supply) is str and POWER_SUPPLY_NAME.fullmatch(power_supply), "invalid selected power supply")
    check(type(ipmi_inventory) is bool, "invalid IPMI inventory selection")
    check(type(cpu_availability) is bool, "invalid CPU availability selection")
    if cpu_topology_cpu is not None:
        check(type(cpu_topology_cpu) is int and 0 <= cpu_topology_cpu <= 9999999,
              "invalid selected logical CPU topology index")
    cache_selected = cpu_cache_cpu is not None or cpu_cache_index is not None
    if cache_selected:
        check(type(cpu_cache_cpu) is int and 0 <= cpu_cache_cpu <= 9999999
              and type(cpu_cache_index) is int and 0 <= cpu_cache_index <= 4095,
              "provide one bounded CPU and cache index together")
    trip_selected = thermal_trip_zone is not None or thermal_trip_index is not None
    if trip_selected:
        check(type(thermal_trip_zone) is str and THERMAL_ZONE.fullmatch(thermal_trip_zone)
              and type(thermal_trip_index) is int and 0 <= thermal_trip_index <= 4095,
              "provide one thermal zone and bounded trip index together")
    if edac_scrub_rate_controller is not None:
        check(type(edac_scrub_rate_controller) is str and EDAC_CONTROLLER.fullmatch(edac_scrub_rate_controller),
              "invalid selected EDAC scrub-rate controller")
    edac_window = edac_window_controller is not None or edac_window_ms is not None
    if edac_window:
        check(type(edac_window_controller) is str and EDAC_CONTROLLER.fullmatch(edac_window_controller)
              and type(edac_window_ms) is int and 1 <= edac_window_ms <= 2000,
              "provide one EDAC controller and a bounded window")
    if edac_controller is not None:
        check(type(edac_controller) is str and EDAC_CONTROLLER.fullmatch(edac_controller),
              "invalid requested EDAC controller")
    nic_requested = network_interface is not None or network_sample_ms is not None
    if nic_requested:
        check(valid_nic_interface(network_interface) and type(network_sample_ms) is int
              and 1 <= network_sample_ms <= 2000, "provide one interface and a bounded NIC window")
    if network_driver_interface is not None:
        check(type(network_driver_interface) is str and DRIVER_IFNAME.fullmatch(network_driver_interface)
              and network_driver_interface not in (".", ".."), "invalid NIC driver interface")
    if network_pci_interface is not None:
        check(valid_nic_interface(network_pci_interface), "invalid requested PCI mapping interface")
    if nvme_controller is not None:
        check(type(nvme_controller) is str and NVME_CONTROLLER.fullmatch(nvme_controller),
              "invalid requested NVMe controller")
    if mmc_card is not None:
        check(type(mmc_card) is str and MMC_CARD.fullmatch(mmc_card), "invalid requested MMC card")
    if thermal_sample_ms is not None:
        check(valid_thermal_wait(thermal_sample_ms), "invalid requested thermal window")
    if pcie_health_sample_ms is not None:
        check(pcie_health_device is not None and type(pcie_health_sample_ms) is int
              and 1 <= pcie_health_sample_ms <= 2000, "provide a PCIe device and a bounded wait")
    if pcie_health_device is not None:
        check(type(pcie_health_device) is str and PCI_BDF.fullmatch(pcie_health_device),
              "invalid requested PCIe health device")
    pressure_requested = pressure_samples is not None or pressure_gap_ms is not None
    if pressure_requested:
        check(valid_pressure_series(pressure_samples, pressure_gap_ms),
              "provide bounded pressure series count and gap")
    if cpufreq_stats_policy is not None:
        check(valid_policy(cpufreq_stats_policy), "invalid CPUFreq statistics policy")
    if cpufreq_policy is not None:
        check(valid_policy(cpufreq_policy), "invalid requested CPU frequency policy")
    if throttle_cpu is not None:
        check(type(throttle_cpu) is int and 0 <= throttle_cpu <= 9_999_999,
              "invalid requested throttle CPU")
    rdma_requested = rdma_device is not None or rdma_port is not None
    if rdma_requested:
        check(type(rdma_device) is str and RDMA_NAME.fullmatch(rdma_device)
              and type(rdma_port) is int and 0 <= rdma_port <= 2**32 - 1,
              "provide one explicit RDMA device and numeric port")
    if i2c_bus is not None:
        check(type(i2c_bus) is int and 0 <= i2c_bus < 2**32, "invalid requested I2C bus")
    hwmon_inputs = (
        ("voltage", voltage_sensor, voltage_channel, 1, "millivolt", "rail_health"),
        ("fan", fan_sensor, fan_channel, 1, "rpm", "cooling_health"),
        ("power", power_sensor, power_channel, 1, "microwatt", "power_health"),
        ("temperature", temperature_sensor, temperature_channel, 2, "unknown", "thermal_health"),
    )
    requested_hwmon = [row for row in hwmon_inputs if row[1] is not None or row[2] is not None]
    for name, sensor, channel, *_ in requested_hwmon:
        check(valid_hwmon_zero_based_selection(sensor, channel) and (name == "voltage" or channel != 0),
              f"invalid requested {name} sensor or channel")
    if hugetlb_size_kib is not None:
        check(type(hugetlb_size_kib) is int and 1 <= hugetlb_size_kib <= 1 << 30
              and not (hugetlb_size_kib & (hugetlb_size_kib - 1)), "invalid requested HugeTLB page size")
    if hdmi_connector is not None:
        check(type(hdmi_connector) is str and len(hdmi_connector) <= 32
              and HDMI_CONNECTOR_NAME.fullmatch(hdmi_connector), "invalid requested HDMI connector")
    if kernel_module is not None:
        check(type(kernel_module) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", kernel_module),
              "invalid selected kernel module")
    if pcie_locality_device is not None:
        check(type(pcie_locality_device) is str and PCI_BDF.fullmatch(pcie_locality_device),
              "invalid selected PCIe locality BDF")
    if block_device is not None:
        check(valid_block_device(block_device), "invalid requested block device")
    if block_queue_device is not None:
        check(valid_block_device(block_queue_device), "invalid requested block queue device")
    if sata_link is not None:
        check(valid_sata_link(sata_link), "invalid requested SATA link")
    if cooling_device is not None:
        check(valid_cooling_device(cooling_device), "invalid requested cooling device")
    if usb_device is not None:
        check(valid_usb_device(usb_device), "invalid requested USB topology device")
    check(type(pcie_aspm_policy) is bool, "invalid PCIe ASPM policy request")
    check(type(thp_policy) is bool, "invalid THP policy request")
    check(type(kernel_taint) is bool, "invalid kernel taint request")
    check(type(accelerator_correlation) is bool, "invalid accelerator correlation request")
    check(type(capabilities) is dict, "unsupported capabilities")
    contracts = capabilities.get("contracts")
    check(type(contracts) is dict, "unsupported capabilities")
    pcie = expected_pcie if supports(contracts, "passive_pcie_expectation", "--require-pcie") else None
    edac = edac_controller if supports(contracts, "passive_edac_health", "--edac-controller",
                                       "selected_snapshot") else None
    nvme = nvme_controller if supports(contracts, "passive_nvme_controller", "--nvme-controller",
                                       "selected_sysfs_attributes_only") else None
    mmc = mmc_card if supports(contracts, "passive_mmc_health", "--mmc-card", "cached_sysfs_only") else None
    nic_row = contracts.get("passive_network_health")
    nic = (network_interface if nic_requested and type(nic_row) is dict
           and type(nic_row.get("schema")) is int and nic_row["schema"] == 1
           and nic_row.get("qualification_flag") == "--network-health-sample-ms"
           and type(nic_row.get("max_sample_wait_ms")) is int
           and network_sample_ms <= nic_row["max_sample_wait_ms"] <= 2000 else None)
    thermal = thermal_sample_ms if supports_thermal_wait(contracts, thermal_sample_ms) else None
    pcie_health = pcie_health_device if supports_pcie_health(contracts, pcie_health_sample_ms) else None
    pcie_wait = pcie_health_sample_ms if pcie_health is not None else None
    pressure_selected = (supports(contracts, "passive_system_health", "--include-system-health")
                         and supports_pressure_series(contracts, pressure_samples, pressure_gap_ms))
    passive = plan(capabilities, run_id, evidence_path, ["system-health", "timeline"], pcie, edac,
                   nic, network_sample_ms if nic is not None else None, nvme, mmc, thermal, pcie_health, pcie_wait,
                   pressure_samples if pressure_selected else None,
                   pressure_gap_ms if pressure_selected else None)
    steps = [{"id": "inventory", "status": "planned"}]
    steps.extend({"id": row["feature"], "status": row["status"]} for row in passive["optional"])
    for ident, requested, selected in (("expected_pcie", expected_pcie, pcie),
                                       ("selected_edac", edac_controller, edac),
                                       ("selected_nic", network_interface, nic),
                                       ("selected_nvme", nvme_controller, nvme),
                                       ("selected_mmc", mmc_card, mmc)):
        steps.append({"id": ident, "status": "not_requested" if requested is None else
                      "planned" if selected is not None else "unsupported"})
    thermal_step = {
        "id": "selected_thermal_window",
        "status": "not_requested" if thermal_sample_ms is None else
                  "planned" if thermal is not None else "unsupported",
    }
    if thermal is not None:
        thermal_step.update(requested_ms=thermal, reading_scope="kernel_reported",
                            sensor_provenance="not_verified")
    steps.append(thermal_step)
    pcie_step = {
        "id": "selected_pcie_health",
        "status": "not_requested" if pcie_health_device is None else
                  "planned" if pcie_health is not None else "unsupported",
    }
    if pcie_health is not None:
        pcie_step.update(device=pcie_health, scope="single_passive_snapshot" if pcie_wait is None
                         else "two_passive_snapshots", hardware_authenticity="not_verified")
        if pcie_wait is not None:
            pcie_step["requested_ms"] = pcie_wait
    steps.append(pcie_step)
    pressure_step = {"id": "selected_pressure_series",
                     "status": "not_requested" if not pressure_requested else
                               "planned" if pressure_selected else "unsupported"}
    if pressure_selected:
        pressure_step.update(sample_count=pressure_samples, requested_gap_ms=pressure_gap_ms,
                             scope="system_proc_pressure", workload_execution="none")
    steps.append(pressure_step)
    if pcie_iommu_device is not None:
        row = contracts.get("passive_pcie_iommu")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "one_kernel_group"
                    and type(row.get("max_members")) is int and row["max_members"] == 1024)
        step = {"id": "selected_pcie_iommu", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "pcie", "iommu", "--device", pcie_iommu_device],
                        scope="standalone_readonly", device=pcie_iommu_device,
                        max_stdout_bytes=PCIE_IOMMU_REPORT_LIMIT, dma_isolation="not_assessed")
        steps.append(step)
    if steering_requested:
        row = contracts.get("passive_network_queue_steering")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_queue_only"
                    and type(row.get("max_mask_bits")) is int and row["max_mask_bits"] == 4096)
        step = {"id": "selected_network_queue_steering", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "network", "queue-steering",
                              "--interface", steering_interface, "--queue", steering_queue],
                        scope="standalone_readonly", interface=steering_interface, queue=steering_queue,
                        max_stdout_bytes=QUEUE_STEERING_LIMIT, traffic_steering="not_assessed")
        steps.append(step)
    if pcie_irqs_device is not None:
        row = contracts.get("passive_pcie_irqs")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_pci_function_only"
                    and type(row.get("max_vectors")) is int and row["max_vectors"] == 1024)
        step = {"id": "selected_pcie_irqs", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "pcie", "irqs", "--device", pcie_irqs_device],
                        scope="standalone_readonly", device=pcie_irqs_device,
                        max_stdout_bytes=PCIE_IRQ_REPORT_LIMIT, routing_health="not_assessed")
        steps.append(step)
    if irq_counts_number is not None:
        row = contracts.get("passive_irq_counts")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_irq_only"
                    and row.get("sample_relation") == "single_proc_read"
                    and type(row.get("max_cpu_columns")) is int and row["max_cpu_columns"] == 4096)
        step = {"id": "selected_irq_counts", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "irq", "counts", "--irq", str(irq_counts_number)],
                        scope="standalone_readonly", irq=irq_counts_number,
                        max_stdout_bytes=IRQ_COUNTS_LIMIT, rate="not_calculated",
                        device_attribution="not_assessed")
        steps.append(step)
    if irq_affinity_number is not None:
        row = contracts.get("passive_irq_affinity")
        selected = (type(row) is dict and type(row.get("schema")) is int
                    and row["schema"] == 1 and row.get("scope") == "explicit_irq_only"
                    and row.get("sample_relation") == "separate_reads")
        step = {"id": "selected_irq_affinity", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "irq", "affinity", "--irq", str(irq_affinity_number)],
                        scope="standalone_readonly", irq=irq_affinity_number,
                        max_stdout_bytes=IRQ_REPORT_LIMIT, routing_health="not_assessed")
        steps.append(step)
    if edac_window:
        row = contracts.get("passive_edac_window")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "selected_controller"
                    and type(row.get("max_sample_wait_ms")) is int
                    and edac_window_ms <= row["max_sample_wait_ms"] <= 2000)
        step = {"id": "selected_edac_window", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "ram", "edac", "--controller", edac_window_controller,
                              "--sample-ms", str(edac_window_ms)],
                        scope="standalone_readonly", max_stdout_bytes=EDAC_WINDOW_LIMIT,
                        requested_wait_ms=edac_window_ms, workload_execution="none",
                        memory_health="not_assessed")
        steps.append(step)
    check(type(board_firmware) is bool, "board firmware selection must be Boolean")
    if board_firmware:
        row = contracts.get("passive_board_firmware")
        supported = (type(row) is dict and row.keys() == {"schema", "scope", "sample_relation"}
                     and type(row["schema"]) is int and row["schema"] == 1
                     and row["scope"] == "dmi_bios_metadata"
                     and row["sample_relation"] == "separate_reads")
        step = {"id": "selected_board_firmware", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "board", "firmware"], scope="standalone_readonly",
                        max_stdout_bytes=8192, device_tree_firmware="not_assessed",
                        device_support="not_verified", firmware_authenticity="not_verified")
        steps.append(step)
    check(type(memory_capacity) is bool, "memory-capacity selection must be Boolean")
    if memory_capacity:
        row = contracts.get("passive_memory_capacity")
        supported = (type(row) is dict and row.keys() == {"schema", "scope"}
                     and type(row["schema"]) is int and row["schema"] == 1
                     and row["scope"] == "procfs_meminfo")
        step = {"id": "selected_memory_capacity", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "memory", "capacity"], scope="standalone_readonly",
                        max_stdout_bytes=MEMORY_CAPACITY_LIMIT, pressure="not_assessed")
        steps.append(step)
    if vmstat_window_ms is not None:
        row = contracts.get("passive_vmstat_window")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and type(row.get("max_sample_wait_ms")) is int
                    and vmstat_window_ms <= row["max_sample_wait_ms"] <= 2000)
        step = {"id": "selected_vmstat_window", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "memory", "vmstat-window", "--sample-ms", str(vmstat_window_ms)],
                        scope="standalone_readonly", max_stdout_bytes=VMSTAT_WINDOW_LIMIT,
                        requested_wait_ms=vmstat_window_ms, workload_execution="none", rate="not_assessed")
        steps.append(step)
    cpufreq = contracts.get("passive_cpufreq_policy")
    cpufreq_supported = (type(cpufreq) is dict and type(cpufreq.get("schema")) is int
                         and cpufreq["schema"] == 1 and cpufreq.get("unit") == "kHz"
                         and cpufreq.get("scope") == "explicit_policy_only")
    cpufreq_step = {"id": "selected_cpufreq_policy",
                    "status": "not_requested" if cpufreq_policy is None else
                              "planned" if cpufreq_supported else "unsupported"}
    if cpufreq_step["status"] == "planned":
        cpufreq_step.update(argv=["eld-engine", "cpufreq", "policy", "--policy", cpufreq_policy],
                            scope="standalone_readonly", throttling="not_assessed")
    steps.append(cpufreq_step)
    if cpufreq_stats_policy is not None:
        row = contracts.get("passive_cpufreq_stats")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_policy_only"
                    and row.get("sample_relation") == "separate_reads")
        step = {"id": "selected_cpufreq_stats", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "cpufreq", "stats", "--policy", cpufreq_stats_policy],
                        scope="standalone_readonly", max_stdout_bytes=CPUFREQ_STATS_LIMIT,
                        continuity="not_assessed", throttling="not_assessed")
        steps.append(step)
    if throttle_cpu is not None:
        row = contracts.get("passive_cpu_thermal_throttle")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_logical_cpu_only")
        step = {"id": "selected_cpu_throttle", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "thermal", "throttle", "--cpu", str(throttle_cpu)],
                        scope="standalone_readonly", max_stdout_bytes=4096,
                        current_throttling="not_assessed")
        steps.append(step)
    taint = contracts.get("passive_kernel_taint")
    taint_supported = (type(taint) is dict and type(taint.get("schema")) is int
                       and taint["schema"] == 1 and taint.get("scope") == "current_kernel_only")
    taint_step = {"id": "kernel_taint",
                  "status": "not_requested" if not kernel_taint else
                            "planned" if taint_supported else "unsupported"}
    if taint_step["status"] == "planned":
        taint_step.update(argv=["eld-engine", "kernel", "taint"], scope="standalone_readonly",
                          root_cause="not_assessed")
    steps.append(taint_step)
    if network_pci_interface is not None:
        row = contracts.get("passive_network_pci_device")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_interface_only")
        step = {"id": "selected_nic_pci_device", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "network", "pci-device", "--interface", network_pci_interface],
                        scope="standalone_readonly", max_stdout_bytes=4096, followup="not_planned")
        steps.append(step)
    if accelerator_correlation:
        specs = (("inventory", "pci_class_metadata_only", 1048576),
                 ("interfaces", "kernel_registration_only", 262144))
        def available(role, scope):
            row = contracts.get("passive_accelerator_" + role)
            return (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == scope)

        step = {"id": "accelerator_pci_correlation", "status": "unsupported"}
        if all(available(role, scope) for role, scope, _ in specs):
            step.update(status="planned", scope="standalone_readonly",
                        captures=[{"argv": ["eld-engine", "accelerator", role], "max_stdout_bytes": bound}
                                  for role, _, bound in specs],
                        next_device_action="not_planned", runtime_probe="not_performed")
        steps.append(step)
    if rdma_requested:
        row = contracts.get("passive_rdma_port")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_local_port_only")
        step = {"id": "selected_rdma_port", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "fabric", "rdma-port", "--device", rdma_device,
                              "--port", str(rdma_port)], scope="standalone_readonly",
                        max_stdout_bytes=RDMA_REPORT_LIMIT, throughput="not_assessed")
        steps.append(step)
    if pcie_aspm_policy:
        row = contracts.get("passive_pcie_aspm_policy")
        selected = (type(row) is dict and type(row.get("schema")) is int
                    and row == {"schema": 1, "scope": "global_sysfs_setting_only"})
        step = {"id": "global_pcie_aspm_policy", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "pcie", "aspm-policy"], scope="standalone_readonly",
                        max_stdout_bytes=2048, link_state="not_assessed", power="not_assessed",
                        state_change="none")
        steps.append(step)
    if thp_policy:
        row = contracts.get("passive_thp_policy")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "global_sysfs_settings_only")
        step = {"id": "global_thp_policy", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "memory", "thp-policy"],
                        scope="standalone_readonly", max_stdout_bytes=4096,
                        allocation="not_assessed")
        steps.append(step)
    if i2c_bus is not None:
        row = contracts.get("passive_i2c_adapter_label")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "logical_adapter_metadata_only")
        step = {"id": "selected_i2c_adapter", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "i2c", "adapter", "--bus", str(i2c_bus)],
                        scope="standalone_readonly", max_stdout_bytes=4096, bus_probe="not_planned")
        steps.append(step)
    if usb_device is not None:
        row = contracts.get("passive_usb_device_link")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "kernel_reported_speed_only")
        step = {"id": "selected_usb_device_link", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "usb", "link", "--device", usb_device],
                        scope="standalone_readonly", max_stdout_bytes=4096,
                        throughput="not_assessed")
        steps.append(step)
    if cooling_device is not None:
        row = contracts.get("passive_thermal_cooling_state")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_cooling_device_only")
        step = {"id": "selected_thermal_cooling_state", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "thermal", "cooling", "--device", cooling_device],
                        scope="standalone_readonly", max_stdout_bytes=4096,
                        physical_cooling="not_assessed")
        steps.append(step)
    if sata_link is not None:
        row = contracts.get("passive_sata_link_speed")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "libata_sysfs_attributes_only")
        step = {"id": "selected_sata_link", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "storage", "sata-link", "--link", sata_link],
                        scope="standalone_readonly", max_stdout_bytes=4096,
                        throughput="not_assessed", drive_health="not_assessed")
        steps.append(step)
    if block_device is not None:
        row = contracts.get("passive_block_io_counters")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "block_layer_counters_only")
        step = {"id": "selected_block_io_counters", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "storage", "block-stats", "--device", block_device],
                        scope="standalone_readonly", max_stdout_bytes=4096,
                        throughput="not_assessed", device_continuity="not_assessed")
        steps.append(step)
    if block_queue_device is not None:
        row = contracts.get("passive_block_queue_profile")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "selected_queue_attributes_only")
        step = {"id": "selected_block_queue_profile", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "storage", "block-queue", "--device", block_queue_device],
                        scope="standalone_readonly", max_stdout_bytes=4096,
                        media_type="not_assessed", throughput="not_assessed")
        steps.append(step)
    for name, sensor, channel, schema, unit, health in requested_hwmon:
        row = contracts.get(f"passive_hwmon_{name}")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == schema
                    and row.get("scope") == "explicit_sensor_channel_only" and row.get("unit") == unit)
        step = {"id": f"selected_hwmon_{name}", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "hwmon", name, "--sensor", sensor, "--channel", str(channel)],
                        scope="standalone_readonly", max_stdout_bytes=4096)
            step[health] = "not_assessed"
            if name == "temperature":
                step["unit"] = unit
        steps.append(step)
    if hugetlb_size_kib is not None:
        row = contracts.get("passive_hugetlb_pool")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_page_size_only")
        step = {"id": "selected_hugetlb_pool", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "memory", "hugepages", "--size-kib", str(hugetlb_size_kib)],
                        scope="standalone_readonly", max_stdout_bytes=8192,
                        counter_unit="pages", allocation="not_assessed")
        steps.append(step)
    if kernel_module is not None:
        row = contracts.get("passive_kernel_module_labels")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_module_only")
        step = {"id": "selected_kernel_module_labels", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "kernel", "module", "--name", kernel_module],
                        scope="standalone_readonly", max_stdout_bytes=4096,
                        module_binary_identity="not_verified", device_firmware="not_assessed")
        steps.append(step)
    if hdmi_connector is not None:
        row = contracts.get("passive_hdmi_connector")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "selected_drm_attributes_only")
        step = {"id": "selected_hdmi_connector", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "hdmi", "connector", "--connector", hdmi_connector],
                        scope="standalone_readonly", max_stdout_bytes=8192, active_timing="not_assessed")
        steps.append(step)
    if pcie_locality_device is not None:
        row = contracts.get("passive_pcie_locality")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_pci_function_only")
        step = {"id": "selected_pcie_locality", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "pcie", "locality", "--device", pcie_locality_device],
                        scope="standalone_readonly", max_stdout_bytes=131072,
                        latency="not_assessed", measured_affinity="not_assessed")
        steps.append(step)
    if pcie_sriov_device is not None:
        row = contracts.get("passive_pcie_sriov")
        selected = (type(row) is dict and type(row.get("schema")) is int and row["schema"] == 1
                    and row.get("scope") == "explicit_pci_function_only")
        step = {"id": "selected_pcie_sriov", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "pcie", "sriov", "--device", pcie_sriov_device],
                        scope="standalone_readonly", max_stdout_bytes=8192,
                        isolation="not_assessed", state_change="none")
        steps.append(step)
    if pcie_runtime_pm_device is not None:
        row = contracts.get("passive_pcie_runtime_pm")
        selected = (type(row) is dict and type(row.get("schema")) is int
                    and row == {"schema": 1, "scope": "explicit_pci_function_only"})
        step = {"id": "selected_pcie_runtime_pm", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "pcie", "runtime-pm", "--device", pcie_runtime_pm_device],
                        scope="standalone_readonly", max_stdout_bytes=8192,
                        energy="not_assessed", state_change="none")
        steps.append(step)
    if runtime_pm_window_requested:
        row = contracts.get("passive_pcie_runtime_pm_window")
        supported = (type(row) is dict and type(row.get("schema")) is int and type(row.get("max_wait_ms")) is int
                     and row == {"schema": 1, "scope": "explicit_pci_function_only", "max_wait_ms": 2000})
        step = {"id": "selected_pcie_runtime_pm_window", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "pcie", "runtime-pm-window", "--device", pcie_runtime_pm_window_device,
                              "--sample-ms", str(pcie_runtime_pm_window_ms)], scope="standalone_readonly",
                        max_stdout_bytes=8192, requested_wait_ms=pcie_runtime_pm_window_ms,
                        energy="not_assessed", state_change="none")
        steps.append(step)
    if pcie_reset_methods_device is not None:
        row = contracts.get("passive_pcie_reset_methods")
        selected = (type(row) is dict and type(row.get("schema")) is int
                    and row == {"schema": 1, "scope": "explicit_pci_function_only"})
        step = {"id": "selected_pcie_reset_methods", "status": "planned" if selected else "unsupported"}
        if selected:
            step.update(argv=["eld-engine", "pcie", "reset-methods", "--device", pcie_reset_methods_device],
                        scope="standalone_readonly", max_stdout_bytes=8192,
                        reset_effectiveness="not_assessed", state_change="none")
        steps.append(step)
    if pci_power_state_device is not None:
        row = contracts.get("passive_pci_power_state")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row == {"schema": 1, "scope": "kernel_reported_d_state_only"})
        step = {"id": "selected_pci_power_state", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "pcie", "power-state", "--device", pci_power_state_device],
                        scope="standalone_readonly", max_stdout_bytes=2048,
                        power_draw="not_assessed", state_change="none")
        steps.append(step)
    if pci_d3cold_policy_device is not None:
        row = contracts.get("passive_pci_d3cold_policy")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row == {"schema": 1, "scope": "kernel_policy_bit_only"})
        step = {"id": "selected_pci_d3cold_policy", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "pcie", "d3cold-policy", "--device", pci_d3cold_policy_device],
                        scope="standalone_readonly", max_stdout_bytes=2048,
                        power_state="not_assessed", power_draw="not_assessed", state_change="none")
        steps.append(step)
    if edac_scrub_rate_controller is not None:
        row = contracts.get("passive_edac_scrub_rate")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row == {"schema": 1, "scope": "legacy_controller_attribute_only"})
        step = {"id": "selected_edac_scrub_rate", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "ram", "edac-scrub-rate", "--controller", edac_scrub_rate_controller],
                        scope="standalone_readonly", max_stdout_bytes=2048,
                        coverage="not_assessed", state_change="none")
        steps.append(step)
    if cpu_availability:
        row = contracts.get("passive_cpu_availability")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row == {"schema": 1, "scope": "kernel_cpu_masks_only", "sample_relation": "separate_reads"})
        step = {"id": "selected_cpu_availability", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "cpu", "availability"],
                        scope="standalone_readonly", max_stdout_bytes=524288,
                        process_affinity="not_assessed", state_change="none")
        steps.append(step)
    if cpu_topology_cpu is not None:
        row = contracts.get("passive_cpu_topology")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row == {"schema": 1, "scope": "kernel_labels_only", "sample_relation": "separate_reads"})
        step = {"id": "selected_cpu_topology", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "cpu", "topology", "--cpu", str(cpu_topology_cpu)],
                        scope="standalone_readonly", max_stdout_bytes=131072,
                        physical_topology="not_verified", state_change="none")
        steps.append(step)
    if cache_selected:
        row = contracts.get("passive_cpu_cache")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row == {"schema": 1, "scope": "kernel_cache_labels_only", "sample_relation": "separate_reads"})
        step = {"id": "selected_cpu_cache", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "cpu", "cache", "--cpu", str(cpu_cache_cpu), "--index", str(cpu_cache_index)],
                        scope="standalone_readonly", max_stdout_bytes=CPU_CACHE_LIMIT,
                        performance="not_assessed", state_change="none")
        steps.append(step)
    if trip_selected:
        row = contracts.get("passive_thermal_trip")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row == {"schema": 1, "scope": "kernel_trip_attributes_only", "sample_relation": "separate_reads"})
        step = {"id": "selected_thermal_trip", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "thermal", "trip", "--zone", thermal_trip_zone, "--trip", str(thermal_trip_index)],
                        scope="standalone_readonly", max_stdout_bytes=THERMAL_TRIP_LIMIT,
                        state_change="none")
        steps.append(step)
    if network_driver_interface is not None:
        row = contracts.get("passive_network_driver_info")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row.get("abi_supported") is True
                     and row == {"schema": 1, "scope": "driver_reported_labels_only", "abi_supported": True})
        step = {"id": "selected_network_driver_info", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "network", "driver-info", "--interface", network_driver_interface],
                        scope="standalone_readonly", max_stdout_bytes=DRIVER_REPORT_LIMIT,
                        hardware_health="not_assessed", state_change="none")
        steps.append(step)
    if ipmi_inventory:
        row = contracts.get("passive_ipmi_class_inventory")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row.get("bmc_commands") is False
                     and row == {"schema": 1, "scope": "sysfs_class_registrations_only", "bmc_commands": False})
        step = {"id": "selected_ipmi_class_inventory", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "inventory", "ipmi"], scope="standalone_readonly",
                        max_stdout_bytes=IPMI_REPORT_LIMIT, bmc_health="not_assessed", state_change="none")
        steps.append(step)
    if power_supply is not None:
        row = contracts.get("passive_power_supply_state")
        supported = (type(row) is dict and type(row.get("schema")) is int
                     and row == {"schema": 1, "scope": "selected_sysfs_status_only", "state_change": "none"})
        step = {"id": "selected_power_supply_state", "status": "planned" if supported else "unsupported"}
        if supported:
            step.update(argv=["eld-engine", "inventory", "power-supply", "--supply", power_supply],
                        scope="standalone_readonly", max_stdout_bytes=POWER_SUPPLY_LIMIT,
                        hardware_health="not_assessed", state_change="none")
        steps.append(step)
    for ident in ("cpu_ram_load", "storage_write", "network_peer", "hardware_fixture"):
        steps.append({"id": ident, "status": "skipped", "reason": "passive_profile"})
    return {"schema_version": 1, "kind": "board_bringup_preview", "execution": "none",
            "hardware_availability": "not_checked", "steps": steps, "passive_plan": passive}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--capabilities", required=True)
    cli.add_argument("--capabilities-sha256", help="independently selected capture SHA-256")
    cli.add_argument("--run-id", required=True)
    cli.add_argument("--evidence-path", required=True)
    cli.add_argument("--require-pcie")
    cli.add_argument("--pcie-iommu-device", help="preview read-only group membership for one PCI function")
    cli.add_argument("--pcie-irqs-device", help="preview read-only interrupt labels for one PCI function")
    cli.add_argument("--irq-counts-number", type=int, help="preview cumulative counts for one explicit Linux IRQ")
    cli.add_argument("--irq-affinity-number", type=int, help="preview read-only affinity for one explicitly selected IRQ")
    cli.add_argument("--power-supply", help="preview read-only state of one selected Linux supply")
    cli.add_argument("--ipmi-inventory", action="store_true", help="preview Linux IPMI class labels only")
    cli.add_argument("--cpu-availability", action="store_true", help="preview a separate read of Linux CPU masks")
    cli.add_argument("--cpu-topology-cpu", type=int, help="preview topology labels for one selected logical CPU")
    cli.add_argument("--cpu-cache-cpu", type=int, help="selected logical CPU (requires --cpu-cache-index)")
    cli.add_argument("--cpu-cache-index", type=int, help="selected cache index (requires --cpu-cache-cpu)")
    cli.add_argument("--thermal-trip-zone", help="selected thermal zone (requires --thermal-trip-index)")
    cli.add_argument("--thermal-trip-index", type=int, help="selected thermal trip (requires --thermal-trip-zone)")
    cli.add_argument("--edac-controller")
    cli.add_argument("--edac-scrub-rate-controller", help="preview the legacy rate attribute for one EDAC controller")
    cli.add_argument("--edac-window-controller", help="preview one selected EDAC controller window")
    cli.add_argument("--edac-window-ms", type=int, help="required with --edac-window-controller")
    cli.add_argument("--steering-interface", help="explicit Linux interface for a queue mask preview")
    cli.add_argument("--steering-queue", help="explicit rx-N or tx-N with --steering-interface")
    cli.add_argument("--network-interface")
    cli.add_argument("--network-sample-ms", type=int)
    cli.add_argument("--network-driver-interface", help="preview read-only driver labels for one selected interface")
    cli.add_argument("--network-pci-interface", help="preview a separate read-only PCI mapping")
    cli.add_argument("--nvme-controller")
    cli.add_argument("--mmc-card")
    cli.add_argument("--thermal-sample-ms", type=int)
    cli.add_argument("--pcie-health-device")
    cli.add_argument("--pcie-health-sample-ms", type=int)
    cli.add_argument("--board-firmware", action="store_true", help="preview DMI BIOS labels only")
    cli.add_argument("--memory-capacity", action="store_true", help="preview one read-only RAM and swap snapshot")
    cli.add_argument("--vmstat-window-ms", type=int, help="preview a read-only VM counter window")
    cli.add_argument("--pressure-series-samples", type=int)
    cli.add_argument("--pressure-series-gap-ms", type=int)
    cli.add_argument("--cpufreq-policy")
    cli.add_argument("--cpufreq-stats-policy", help="preview statistics for one explicit CPUFreq policy")
    cli.add_argument("--i2c-adapter-bus", type=int, help="preview a selected logical I2C label")
    cli.add_argument("--pcie-locality-device", help="preview locality for one selected PCI function")
    cli.add_argument("--pci-d3cold-policy-device", help="preview one read-only PCI D3cold policy bit")
    cli.add_argument("--pci-power-state-device", help="preview one kernel-reported PCI D-state label")
    cli.add_argument("--pcie-reset-methods-device", help="preview read-only reset-method labels for one PCI function")
    cli.add_argument("--pcie-runtime-pm-window-device", help="preview a runtime-PM window for one selected PCI function")
    cli.add_argument("--pcie-runtime-pm-window-ms", type=int, help="explicit runtime-PM window delay from 1 to 2000 ms")
    cli.add_argument("--pcie-runtime-pm-device", help="preview runtime power status for one selected PCI function")
    cli.add_argument("--pcie-sriov-device", help="preview SR-IOV counts for one selected PCI function")
    cli.add_argument("--hdmi-connector", help="preview one selected DRM HDMI connector")
    cli.add_argument("--kernel-module", help="preview one explicitly selected kernel-module label set")
    cli.add_argument("--hugetlb-size-kib", type=int, help="preview one explicitly selected HugeTLB pool")
    cli.add_argument("--temperature-sensor", help="preview one raw temperature input with --temperature-channel")
    cli.add_argument("--temperature-channel", type=int)
    cli.add_argument("--power-sensor", help="preview one power input; use with --power-channel")
    cli.add_argument("--power-channel", type=int)
    cli.add_argument("--fan-sensor", help="preview one fan input; use with --fan-channel")
    cli.add_argument("--fan-channel", type=int)
    cli.add_argument("--voltage-sensor", help="preview one voltage channel on this sensor")
    cli.add_argument("--voltage-channel", type=int)
    cli.add_argument("--block-queue-device", help="preview one selected block-device queue profile")
    cli.add_argument("--block-stats-device", help="preview one block-device counter snapshot")
    cli.add_argument("--sata-link", help="preview one selected SATA topology link")
    cli.add_argument("--thermal-cooling-device", help="preview one cooling device state")
    cli.add_argument("--usb-link-device", help="preview a selected read-only USB topology link")
    cli.add_argument("--pcie-aspm-policy", action="store_true", help="preview a read-only global PCIe ASPM observation")
    cli.add_argument("--thp-policy", action="store_true", help="preview read-only global THP settings")
    cli.add_argument("--rdma-device", help="preview one local RDMA port with --rdma-port")
    cli.add_argument("--rdma-port", type=int)
    cli.add_argument("--throttle-cpu", type=int, help="preview one selected CPU throttle snapshot")
    cli.add_argument("--kernel-taint", action="store_true")
    cli.add_argument("--accelerator-correlation", action="store_true")
    args = cli.parse_args()
    try:
        if args.power_supply is not None:
            check(args.capabilities_sha256 is not None, "power supply preview requires a selected capabilities SHA-256")
        if args.ipmi_inventory:
            check(args.capabilities_sha256 is not None, "IPMI preview requires a selected capabilities SHA-256")
        out = preview(read_selected_json(args.capabilities, args.capabilities_sha256), args.run_id, args.evidence_path,
                      args.require_pcie, args.edac_controller, args.network_interface,
                      args.network_sample_ms, args.nvme_controller, args.mmc_card, args.thermal_sample_ms,
                      args.pcie_health_device, args.pcie_health_sample_ms,
                      args.pressure_series_samples, args.pressure_series_gap_ms, args.cpufreq_policy,
                      args.kernel_taint, network_pci_interface=args.network_pci_interface,
                      accelerator_correlation=args.accelerator_correlation, throttle_cpu=args.throttle_cpu,
                      rdma_device=args.rdma_device, rdma_port=args.rdma_port, thp_policy=args.thp_policy,
                      i2c_bus=args.i2c_adapter_bus, usb_device=args.usb_link_device,
                      cooling_device=args.thermal_cooling_device, sata_link=args.sata_link,
                      block_device=args.block_stats_device, voltage_sensor=args.voltage_sensor,
                      voltage_channel=args.voltage_channel, block_queue_device=args.block_queue_device,
                      fan_sensor=args.fan_sensor, fan_channel=args.fan_channel,
                      power_sensor=args.power_sensor, power_channel=args.power_channel,
                      temperature_sensor=args.temperature_sensor, temperature_channel=args.temperature_channel,
                      hugetlb_size_kib=args.hugetlb_size_kib, kernel_module=args.kernel_module, pcie_locality_device=args.pcie_locality_device,
                      hdmi_connector=args.hdmi_connector, vmstat_window_ms=args.vmstat_window_ms,
                      edac_window_controller=args.edac_window_controller, edac_window_ms=args.edac_window_ms,
                      irq_affinity_number=args.irq_affinity_number, pcie_irqs_device=args.pcie_irqs_device,
                      irq_counts_number=args.irq_counts_number, steering_interface=args.steering_interface,
                      steering_queue=args.steering_queue, pcie_iommu_device=args.pcie_iommu_device,
                      cpufreq_stats_policy=args.cpufreq_stats_policy, memory_capacity=args.memory_capacity,
                      board_firmware=args.board_firmware, pcie_sriov_device=args.pcie_sriov_device,
                      pcie_runtime_pm_device=args.pcie_runtime_pm_device,
                      pcie_runtime_pm_window_device=args.pcie_runtime_pm_window_device,
                      pcie_runtime_pm_window_ms=args.pcie_runtime_pm_window_ms,
                      pcie_reset_methods_device=args.pcie_reset_methods_device,
                      pcie_aspm_policy=args.pcie_aspm_policy,
                      pci_power_state_device=args.pci_power_state_device,
                      pci_d3cold_policy_device=args.pci_d3cold_policy_device,
                      edac_scrub_rate_controller=args.edac_scrub_rate_controller,
                      cpu_availability=args.cpu_availability,
                      cpu_topology_cpu=args.cpu_topology_cpu, cpu_cache_cpu=args.cpu_cache_cpu,
                      cpu_cache_index=args.cpu_cache_index, thermal_trip_zone=args.thermal_trip_zone,
                      thermal_trip_index=args.thermal_trip_index, network_driver_interface=args.network_driver_interface,
                      ipmi_inventory=args.ipmi_inventory, power_supply=args.power_supply)
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Preview rejected: {exc}\n")
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
