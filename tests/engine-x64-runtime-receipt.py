import hashlib,json,pathlib,sys
EXPECTED=set(["iio_humidity_temperature","network_peer_receipt","offline_amdgpu_ras","offline_hdc2010_capture","offline_network_driver_info","offline_nvidia_health","offline_tegrastats","passive_accelerator_interfaces","passive_accelerator_inventory","passive_block_discard_limits","passive_block_io_counters","passive_block_io_window","passive_block_queue_cache","passive_block_queue_policy","passive_block_queue_profile","passive_block_scheduler","passive_block_transfer_limits","passive_block_zoned","passive_board_firmware","passive_boot_uptime","passive_cpu_availability","passive_cpu_cache","passive_cpu_capacity","passive_cpu_idle_accounting","passive_cpu_idle_driver","passive_cpu_idle_state","passive_cpu_self_placement","passive_cpu_smt","passive_cpu_thermal_throttle","passive_cpu_topology","passive_cpufreq_policy","passive_cpufreq_stats","passive_edac_health","passive_edac_scrub_rate","passive_edac_window","passive_hdmi_connector","passive_hugetlb_pool","passive_hwmon_fan","passive_hwmon_power","passive_hwmon_temperature","passive_hwmon_voltage","passive_i2c_adapter_label","passive_ipmi_class_inventory","passive_irq_affinity","passive_irq_counts","passive_kernel_clocksource","passive_kernel_module_labels","passive_kernel_taint","passive_memory_capacity","passive_mmc_health","passive_network_carrier_directions","passive_network_driver_binding","passive_network_driver_info","passive_network_health","passive_network_interface_assignment","passive_network_interface_limits","passive_network_link_state","passive_network_pci_device","passive_network_queue_steering","passive_network_queue_topology","passive_nvme_controller","passive_observation_timeline","passive_pci_d3cold_policy","passive_pci_power_state","passive_pcie_aspm_policy","passive_pcie_expectation","passive_pcie_health","passive_pcie_iommu","passive_pcie_irqs","passive_pcie_locality","passive_pcie_reset_methods","passive_pcie_runtime_pm","passive_pcie_runtime_pm_window","passive_pcie_sriov","passive_power_supply_state","passive_qualification","passive_rdma_port","passive_sata_link_speed","passive_system_health","passive_thermal_cooling_state","passive_thermal_trip","passive_thermal_window","passive_thp_policy","passive_usb_device_link","passive_usb_device_link_window","passive_vmstat_reclaim","passive_vmstat_window","pcie_saved_snapshot","pressure_series","qualification_plan","storage_mmc_health","storage_nvme_smart_decode","stress_cooperative_stop","stress_evidence_run_id"])
def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError('duplicate metadata key')
        out[k]=v
    return out
def validate(version,raw):
    if version!=b'eld-engine 0.4.0\n' or len(raw)>65536 or not raw.endswith(b'\n') or len(raw.splitlines())!=1:
        raise ValueError('unexpected version or capabilities framing')
    p=json.loads(raw,object_pairs_hook=unique)
    want={'capabilities_schema_version':1,'package_version':'0.4.0','architecture':'x86_64','os_target':'linux','hardware_availability':'not_checked'}
    if set(p)!=set(want)|{'contracts'} or any(p[k]!=v for k,v in want.items()):
        raise ValueError('runtime metadata mismatch')
    if set(p['contracts'])!=EXPECTED or not all(type(v) is dict for v in p['contracts'].values()):
        raise ValueError('compiled contract set mismatch')
    return hashlib.sha256(raw).hexdigest()
if __name__=='__main__':
    ver,cap=map(pathlib.Path,sys.argv[1:])
    digest=validate(ver.read_bytes(),cap.read_bytes())
    report={'source':'59b8bab7c037822168bd8480ed3ff4e1c2c089ac','tree':'46390bf87dcc9bde921bfa8c63b735e77c593503','payloadSHA256':'15a05d99cdb298728908b700fed98dc4b81d89024020a7da87ce9ac7b5a5aaaf','capabilitiesSHA256':digest,'contractCount':len(EXPECTED),'hardwareChecked':False,'releaseQualified':False}
    print('::notice title=Exact x86-64 Linux Engine startup and capabilities::'+json.dumps(report,sort_keys=True,separators=(',',':')))
