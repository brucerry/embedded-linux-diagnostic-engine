# Board power-rail observations

## Selected INA3221 power-rail readings

`eld-engine power ina3221 --node 1-0040` reads the rail label, bus voltage
(mV), and current (mA) of a selected INA3221 kernel device, where present
on Jetson Orin and other supported boards. Use your board’s actual bus and
address; there is no probing across buses or hard-coded rail mapping.
Readings are sequential, not simultaneous. The tool does not estimate
power, set current limits, or contact a raw I2C device. Missing metrics
remain unavailable, not zero.
[Kernel driver ABI](https://docs.kernel.org/hwmon/ina3221.html)

## Read one hwmon power channel

`eld-engine hwmon power --sensor hwmon0 --channel 1` reads only the selected
`power1_input` attribute. Select the actual sensor and channel using the board
or driver documentation. The reading is a signed decimal string in
microwatts. Missing input is not zero, and the tool does not substitute a
power average, calculate whole-board draw, or change any controls. Driver
reads may still access the selected hardware.

```sh
python3 -B scripts/check_hwmon_power_evidence.py --report power.json \
  --sensor hwmon0 --channel 1 --expected-sha256 "$RECORDED_STDOUT_SHA256"
```

The verifier checks source bytes against the selected digest, sensor and
channel, not hardware identity. [Linux hwmon power ABI](https://docs.kernel.org/hwmon/sysfs-interface.html#power)

Verify the command preview and digest-bound receipt using one explicitly
selected channel:

```sh
python3 -B tests/hub_passive_smoke.py ./eld-engine --power-sensor hwmon0 --power-channel 1
```

The smoke checks the report contract, not the physical accuracy of the sensor.
An unavailable input is not an observed zero or a power diagnostic failure.

## Read saved Linux powercap inventory

`eld-engine inventory` may include powercap energy counters and power
readings exposed by the kernel. Save stdout and check a specific zone offline:

```sh
python3 scripts/check_powercap_zone_evidence.py \
  --inventory inventory.json --zone intel-rapl:0 --expected-sha256 SHA256
```

Choose the actual zone and use a separately recorded inventory digest.
A missing or truncated observation is not proof that the device lacks the
zone. The checker does not sum parent and child readings, calculate watts
from energy, infer power health, or read or change hardware settings.

## Read one hwmon voltage channel

```sh
eld-engine hwmon voltage --sensor hwmon0 --channel 0
```

Choose a sensor and channel identified by the board or driver. Voltage
channels start at zero. The read-only JSON preserves signed millivolts
as emitted by the driver and distinguishes an observed zero from an
unavailable channel. It does not scale a board-specific divider, identify
a rail, or judge power health. [Linux hwmon voltage ABI](https://docs.kernel.org/hwmon/sysfs-interface.html#voltages)

To validate saved stdout without reading the device, use an independently
recorded digest and the selected sensor and channel:

```sh
python3 -B scripts/check_hwmon_voltage_evidence.py --report voltage.json \
  --sensor hwmon0 --channel 0 --expected-sha256 "$VOLTAGE_SHA256"
```

## Inspect one Linux power supply

```sh
eld-engine inventory power-supply --supply AC
```

Replace `AC` with the exact entry name under `/sys/class/power_supply`. The
selected class registration must resolve to its matching device entry. The
command reads only `type`, `online` and `present`, where the driver exposes them.
It preserves the [kernel online codes](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-class-power):
0 offline, 1 online fixed, and 2 online programmable. It never switches modes.
Missing fields differ from a reported zero or false. The reads are not atomic.
No serial numbers, voltage/current, delivery capacity, redundancy, or health
are inferred. See the [Linux power supply class](https://docs.kernel.org/power/power_supply_class.html).

Verify a previously saved report offline against its independently recorded
digest and the exact supply name:

```sh
python3 scripts/check_power_supply_state.py --report supply.json --supply AC --expected-sha256 "$REPORT_SHA256"
```

The verifier does not query the board or establish supply health.

The bring-up planner can preview this command with `--power-supply AC` and
a trusted `--capabilities-sha256`. It emits the command only when the saved
capabilities match the passive power-supply contract. The preview never
executes the command or guesses which supply is present.
