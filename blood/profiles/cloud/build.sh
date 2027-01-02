#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
[[ $(uname -sm) == "Linux x86_64" ]]
mkdir -p "${1:?provide output directory}"
out=$(realpath "$1")
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/blood"
cp -r "$root"/{tools,src,package.blood,package.lock} "$stage/blood/"
ln -s "$root/../src" "$stage/src"
if [[ -n ${GUEST_ADDRESS:-} ]]; then
  cp -r "$here" "$stage/profile"
  here="$stage/profile"
  python3 "$here/address.py" "$here" "$stage/blood" "$GUEST_ADDRESS"
fi
cp "$here/cloud.py" "$here/inventory.py" "$stage/blood/tools/"
python3 "$here/cloud.py" "$stage/blood"
cd "$stage/blood"
unset BLOOD_DB
args=()
if [[ -n ${BLOOD_SOURCE:-} ]]; then args+=(--blood-source "$BLOOD_SOURCE"); fi
python3 tools/build.py --entry cowrie.main "${args[@]}" --honeyfs "$stage/honeyfs" -o "$out/sensor"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-"$stage/target"}
cp -r "$root/transport-rs" "$stage/bridge"
python3 "$here/bridge.py" "$stage/bridge/src/main.rs"
cargo build --release --locked --manifest-path "$stage/bridge/Cargo.toml"
cp "$CARGO_TARGET_DIR/release/cowrie-bridge" "$here/site.toml" "$out/"
