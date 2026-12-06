#!/usr/bin/env bash
set -euo pipefail
umask 077
lane="$(cd "$(dirname "$0")" && pwd -P)"
w="$(mktemp -d "${RUNNER_TEMP:?}/engine-filogic-metadata.XXXXXXXX")"
cd "$w"
phase=public-metadata-fetch
trap 'r=$?; if ((r)); then printf "::error title=Filogic metadata phase::%s exited %d\n" "$phase" "$r"; fi' EXIT
url=https://downloads.openwrt.org/releases/24.10.8/targets/mediatek/filogic
for f in sha256sums sha256sums.asc profiles.json version.buildinfo; do
    curl -q --proto '=https' --proto-redir '=https' --fail --location --silent --show-error --connect-timeout 15 --max-time 40 --max-filesize 600000 "$url/$f" -o "$f"
done
phase=signature
key="$lane/../hosted-openwrt-sdk-native-ipk/openwrt-nitrokey.asc"
printf '%s  %s\n' 334d8760642bf986e87ffa4eef3860df11941c38241956a9ebc6d90f8ab6f9a3 "$key" | sha256sum -c -
install -d -m 0700 "$PWD/gnupg"
gpg --homedir "$PWD/gnupg" --batch --no-autostart --dearmor --output "$PWD/gnupg/key.gpg" "$key"
g=(gpg --homedir "$PWD/gnupg" --batch --no-options --no-autostart --no-default-keyring --keyring "$PWD/gnupg/key.gpg" --no-auto-key-retrieve --status-fd 1 --verify sha256sums.asc)
"${g[@]}" sha256sums > gpg.status 2>gpg.stderr
phase=negative-signature-control
cp sha256sums tampered
printf 'tampered\n' >> tampered
if "${g[@]}" tampered > wrong.status 2>wrong.stderr; then exit 1; fi
grep -q 'BADSIG' wrong.status
phase=signed-metadata-admission
python3 -IB "$lane/admit.py" "$w"
