#!/usr/bin/env python3
"""Group saved queue and PCI device observations for one selected interface."""
import argparse
import json

from check_hub_evidence import check, read_bounded
from check_network_driver_binding import verify as verify_binding
from check_network_pci_device import verify as verify_pci
from check_network_queue_evidence import verify as verify_queues


def summarize(queues, queue_sha256, pci_device, pci_sha256, interface, *, binding=None, binding_sha256=None):
    check((binding is None) == (binding_sha256 is None), "provide binding report and digest together")
    result = {
        "schema_version": 1,
        "kind": "offline_network_topology_summary",
        "interface": interface,
        "queues": verify_queues(queues, interface, queue_sha256),
        "pci_device": verify_pci(pci_device, interface, pci_sha256),
        "association": "interface_label_only",
        "target_continuity": "not_assessed",
        "device_sampled": False,
    }
    if binding is not None:
        result["driver_binding"] = verify_binding(binding, interface, binding_sha256)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for flag in ("interface", "queues", "queue-sha256", "pci-device", "pci-sha256"):
        cli.add_argument("--" + flag, required=True)
    cli.add_argument("--binding")
    cli.add_argument("--binding-sha256")
    args = cli.parse_args()
    if (args.binding is None) != (args.binding_sha256 is None):
        cli.error("provide --binding and --binding-sha256 together")
    try:
        summary = summarize(
            read_bounded(args.queues), args.queue_sha256,
            read_bounded(args.pci_device), args.pci_sha256, args.interface,
            binding=read_bounded(args.binding, max_bytes=4096) if args.binding is not None else None,
            binding_sha256=args.binding_sha256,
        )
    except (OSError, ValueError, RecursionError) as exc:
        cli.exit(1, f"Network topology reports rejected: {exc}\n")
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
