#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# != 4 ]]; then exit 64; fi
source_root=$(realpath -- "$1")
asset=$(realpath -- "$2")
root=$(realpath -- "$3")
fixture=$(cd -- "$(dirname -- "$0")" && pwd -P)
[[ "$(git -C "$source_root" rev-parse HEAD)" == 59b8bab7c037822168bd8480ed3ff4e1c2c089ac ]]
[[ "$(git -C "$source_root" rev-parse 'HEAD^{tree}')" == 46390bf87dcc9bde921bfa8c63b735e77c593503 ]]
[[ -z "$(git -C "$source_root" status --porcelain=v1)" ]]
[[ "$root" == "$RUNNER_TEMP"/engine-openwrt-psi.* ]]
v="$4"
case "$v" in
  23.05.5)
    kernel=5.15.167
    signed_key=openwrt-snapshot.asc
    key_hash=cc745af6043fd33b3407cd83d0f5e7476a01fc15328cacf576c083bd7987fcbd
    signer=6D9278A33A9AB3146262DCECF93525A88B699029
    primary=54CC74307A2C6DC9CE618269CD84BCED626471F1
    manifest=c2b63573f45e2f59fa130d943097373d0a65afe1e74862343037fcffc3423720
    image_hash=c9c6b55839da40d83d18bd30f58a58dfdbbb1377aa3a5247b5352d35c92d9c4f
    image_size=30343680
    base=https://archive.openwrt.org/releases/23.05.5/targets/armsr/armv8
    ;;
  24.10.8)
    kernel=6.6.144
    signed_key=openwrt-nitrokey.asc
    key_hash=334d8760642bf986e87ffa4eef3860df11941c38241956a9ebc6d90f8ab6f9a3
    signer=92C561DE55AE6552F3C736B82B0151090606D1D9
    primary=8A8BC12F46B836C0F9CDB36F1D53D1877742E911
    manifest=108da481773a0c4fdb09642272f4a207358101423af26b67166c9347f12fb33e
    image_hash=49e731ff5ce62470241f4f657953b988c33fe4d587eee328f1560729950ab346
    image_size=39465472
    base=https://downloads.openwrt.org/releases/24.10.8/targets/armsr/armv8
    ;;
  *) exit 64 ;;
esac
[[ "$(sha256sum "$fixture/$signed_key" | cut -d' ' -f1)" == "$key_hash" ]]
mkdir -m700 "$root/gpg"
gpg --homedir "$root/gpg" --no-autostart --batch --dearmor --output "$root/openwrt-key.gpg" "$fixture/$signed_key"
image="openwrt-${v}-armsr-armv8-generic-initramfs-kernel.bin"
cp -- "$fixture/metadata/$v/sha256sums" "$fixture/metadata/$v/sha256sums.asc" "$root/"
[[ "$(sha256sum "$root/sha256sums" | cut -d' ' -f1)" == "$manifest" ]]
gpgv --homedir "$root/gpg" --keyring "$root/openwrt-key.gpg" --status-fd 1 "$root/sha256sums.asc" "$root/sha256sums" > "$root/signature" 2>"$root/signature-stderr"
awk -v signer="$signer" -v primary="$primary" '/^\[GNUPG:\] VALIDSIG/{n++; if($3!=signer || $NF!=primary) exit 1} END{if(n!=1) exit 1}' "$root/signature"
if grep -qE 'BADSIG|ERRSIG|EXPKEYSIG|REVKEYSIG|EXPSIG' "$root/signature"; then exit 1; fi
[[ "$(grep -Fc "$image" "$root/sha256sums")" == 1 ]]
grep -Fx "$image_hash *$image" "$root/sha256sums" >/dev/null
complete=false
origins=("$base")
if [[ "$v" == 23.05.5 ]]; then
  origins+=(https://downloads.openwrt.org/releases/23.05.5/targets/armsr/armv8)
fi
for origin in "${origins[@]}"; do
  if curl --proto "=https" --proto-redir "=https" -fLsS --connect-timeout 15 --max-time 100 --max-filesize "$image_size" "$origin/$image" -o "$root/image.partial" &&
     [[ "$(stat -c %s "$root/image.partial")" = "$image_size" ]] &&
     [[ "$(sha256sum "$root/image.partial" | cut -d' ' -f1)" = "$image_hash" ]]; then
    mv -- "$root/image.partial" "$root/$image"
    complete=true
    break
  fi
done
[[ "$complete" == true ]]
hash="$image_hash"
engine=$(sha256sum "$asset" | cut -d' ' -f1)
[[ "$engine" =~ ^[a-f0-9]{64}$ ]]
sed "s/ENGINE_SHA_FROM_SAME_JOB/$engine/g" "$fixture/guest-probe.sh" > "$root/guest-probe.sh"
python3 -B "$fixture/engine-initramfs.py" "$asset" "$root/engine-inert-ingress.cpio" "$root/guest-probe.sh" "$engine" > "$root/initrd-digest"
python3 -B "$fixture/engine_guest.py" "$root" "$root/$image" "$engine" "$kernel" > "$root/guest-receipt"
grep -aFq "OpenWrt $v," "$root/engine-uart.log"
digest(){ sha256sum "$root/$1.json" | cut -d' ' -f1; }
{
python3 -B "$source_root/scripts/check_cpu_availability.py" --report "$root/cpu-masks.json" --expected-sha256 "$(digest cpu-masks)"
python3 -B "$source_root/scripts/check_pressure_evidence.py" --report "$root/pressure.json" --expected-sha256 "$(digest pressure)" --evidence snapshot
python3 -B "$source_root/scripts/check_pressure_evidence.py" --report "$root/pressure-series.json" --expected-sha256 "$(digest pressure-series)" --evidence series --expected-samples 2 --expected-gap-ms 100
python3 -B "$fixture/crosscheck.py" "$root"
} > "$root/validator-receipt.jsonl"
printf '::notice title=OpenWrt full guest CPU and PSI::source=%s; image=%s; engine=%s; kernel=%s; architecture=aarch64; nic=none; cpuMask=verified; psiReports=verified; validator=%s; physicalClaim=false\n' "$(git -C "$source_root" rev-parse HEAD)" "$hash" "$engine" "$kernel" "$(sha256sum "$root/validator-receipt.jsonl" | cut -d' ' -f1)"
