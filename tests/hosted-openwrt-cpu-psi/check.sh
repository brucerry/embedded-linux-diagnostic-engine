#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# != 3 ]]; then exit 64; fi
source_root=$(realpath -- "$1")
asset=$(realpath -- "$2")
root=$(realpath -- "$3")
fixture=$(cd -- "$(dirname -- "$0")" && pwd -P)
[[ "$(git -C "$source_root" rev-parse HEAD)" == 59b8bab7c037822168bd8480ed3ff4e1c2c089ac ]]
[[ "$(git -C "$source_root" rev-parse 'HEAD^{tree}')" == 46390bf87dcc9bde921bfa8c63b735e77c593503 ]]
[[ -z "$(git -C "$source_root" status --porcelain=v1)" ]]
[[ "$root" == "$RUNNER_TEMP"/engine-openwrt-psi.* ]]
[[ "$(sha256sum "$fixture/openwrt-nitrokey.asc" | cut -d' ' -f1)" == 334d8760642bf986e87ffa4eef3860df11941c38241956a9ebc6d90f8ab6f9a3 ]]
mkdir -m700 "$root/gpg"
gpg --homedir "$root/gpg" --no-autostart --batch --dearmor --output "$root/openwrt-nitrokey.gpg" "$fixture/openwrt-nitrokey.asc"
base=https://downloads.openwrt.org/releases/25.12.6/targets/armsr/armv8
image=openwrt-25.12.6-armsr-armv8-generic-initramfs-kernel.bin
for f in sha256sums sha256sums.asc "$image"; do
  limit=524288; if [[ "$f" == "$image" ]]; then limit=40000000; fi
  curl -fLsS --retry 2 --retry-max-time 50 --max-time 90 --max-filesize "$limit" "$base/$f" -o "$root/$f"
done
[[ "$(sha256sum "$root/sha256sums" | cut -d' ' -f1)" == eef9bcd2a1c517436a3bf9a1cee060d22e959e29a3e725ff108c92ee60ca5ec8 ]]
gpgv --homedir "$root/gpg" --keyring "$root/openwrt-nitrokey.gpg" --status-fd 1 "$root/sha256sums.asc" "$root/sha256sums" > "$root/signature" 2>"$root/signature-stderr"
awk '/^\[GNUPG:\] VALIDSIG/{n++; if($3!="92C561DE55AE6552F3C736B82B0151090606D1D9" || $NF!="8A8BC12F46B836C0F9CDB36F1D53D1877742E911") exit 1} END{if(n!=1) exit 1}' "$root/signature"
if grep -qE 'BADSIG|ERRSIG|EXPKEYSIG|REVKEYSIG|EXPSIG' "$root/signature"; then exit 1; fi
hash=$(sha256sum "$root/$image" | cut -d' ' -f1)
[[ "$(stat -c %s "$root/$image")" = 35754496 ]]
[[ "$hash" = 2b1f0796ec31201b609643beca48de20d75f2879104a20adba327cbaf64b5f2b ]]
[[ "$(grep -Fc "$image" "$root/sha256sums")" == 1 ]]
grep -Fx "$hash *$image" "$root/sha256sums" >/dev/null
engine=$(sha256sum "$asset" | cut -d' ' -f1)
[[ "$engine" =~ ^[a-f0-9]{64}$ ]]
sed "s/ENGINE_SHA_FROM_SAME_JOB/$engine/g" "$fixture/guest-probe.sh" > "$root/guest-probe.sh"
python3 -B "$fixture/engine-initramfs.py" "$asset" "$root/engine-inert-ingress.cpio" "$root/guest-probe.sh" "$engine" > "$root/initrd-digest"
python3 -B "$fixture/engine_guest.py" "$root" "$root/$image" "$engine" > "$root/guest-receipt"
grep -aq 'OpenWrt 25.12.6,' "$root/engine-uart.log"
digest(){ sha256sum "$root/$1.json" | cut -d' ' -f1; }
{
python3 -B "$source_root/scripts/check_cpu_availability.py" --report "$root/cpu-masks.json" --expected-sha256 "$(digest cpu-masks)"
python3 -B "$source_root/scripts/check_pressure_evidence.py" --report "$root/pressure.json" --expected-sha256 "$(digest pressure)" --evidence snapshot
python3 -B "$source_root/scripts/check_pressure_evidence.py" --report "$root/pressure-series.json" --expected-sha256 "$(digest pressure-series)" --evidence series --expected-samples 2 --expected-gap-ms 100
python3 -B "$fixture/crosscheck.py" "$root"
} > "$root/validator-receipt.jsonl"
printf '::notice title=OpenWrt full guest CPU and PSI::source=%s; image=%s; engine=%s; kernel=6.12.112; architecture=aarch64; nic=none; cpuMask=verified; psiReports=verified; validator=%s; physicalClaim=false\n' "$(git -C "$source_root" rev-parse HEAD)" "$hash" "$engine" "$(sha256sum "$root/validator-receipt.jsonl" | cut -d' ' -f1)"
