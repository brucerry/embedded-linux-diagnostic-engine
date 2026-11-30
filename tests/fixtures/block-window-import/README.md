# Block window import fixtures

These synthetic files contain no board identity or measured throughput. The
selected device is `sda`, the requested wait is 250 ms, and no command ran.
Pass `capabilities.json` and either report with the selected SHA-256 values
in the corresponding receipt's `inputs`. The output must match that receipt.

- `observed`: 11 reported counter fields, including zero deltas as real values.
- `not-comparable`: no counter fields or field count. The fixture models a
  kernel that did not expose `diskseq`.

A consumer must distinguish these statuses. The digest references select
bytes; they do not establish hardware identity or source authenticity.
