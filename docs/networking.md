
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
