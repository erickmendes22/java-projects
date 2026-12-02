#!/usr/bin/env bash
set -euo pipefail
test "$#" -eq 2
abi="$1"
out="$2"
case "$abi:$(uname -m)" in
  arm64:aarch64|x86_64:x86_64) ;;
  *) echo "Incorrect native runner architecture"; exit 2;;
esac
mkdir -p "$out"
out="$(realpath "$out")"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/home" "$tmp/install"
curl --fail --silent --show-error --location --retry 3 --retry-all-errors \
  --connect-timeout 20 --max-time 180 --proto '=https' --proto-redir '=https' \
  https://antigravity.google/cli/install.sh -o "$tmp/install.sh"
env -i HOME="$tmp/home" USER=runner LOGNAME=runner LANG=C.UTF-8 \
  PATH=/usr/local/bin:/usr/bin:/bin TERM=dumb CI=true SHELL=/bin/bash \
  bash "$tmp/install.sh" --dir "$tmp/install"
installed="$tmp/install/agy"
test -x "$installed"
cp -L "$installed" "$out/agy-$abi.bin"
chmod 755 "$out/agy-$abi.bin"
readelf -h "$out/agy-$abi.bin"
case "$abi" in
  arm64) readelf -h "$out/agy-$abi.bin" | grep -q 'AArch64';;
  x86_64) readelf -h "$out/agy-$abi.bin" | grep -q 'X86-64';;
esac
mkdir "$tmp/verify-home"
rm -rf "$tmp/home"
env -i HOME="$tmp/verify-home" PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 TERM=dumb \
  timeout 45 "$out/agy-$abi.bin" --version | tee "$out/agy-$abi.version"
test -s "$out/agy-$abi.version"
env -i HOME="$tmp/verify-home" PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 TERM=dumb \
  timeout 45 "$out/agy-$abi.bin" acp --help > "$tmp/acp-help" 2>&1
if ! grep -q -- '--login' "$tmp/acp-help"; then
  cat "$tmp/acp-help"
  echo "Official CLI did not expose interactive Google login"
  exit 1
fi
(cd "$out"; sha256sum "agy-$abi.bin" > "agy-$abi.sha256")
printf '%s\n' 'Official source: https://antigravity.google/cli/install.sh' \
  'Documentation: https://antigravity.google/docs/cli/getting-started' > "$out/agy-$abi.source"
