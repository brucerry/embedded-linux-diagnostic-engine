# USB link-window import examples

The files are synthetic, with a fixed selector `1-3.2` and requested interval
of 250 ms. Neither case opens a device or represents physical test evidence.

- `observed` includes two kernel-reported speeds as strings. The receipt
  does not prove a physical transition, device identity, or throughput.
- `not-comparable` represents a changed or unavailable registration; no
  speed is present and a consumer must not substitute zero or keep stale data.

The digest of the report must match `report_sha256` in the expected receipt.
Verify the example with `scripts/check_usb_link_window_evidence.py`.
