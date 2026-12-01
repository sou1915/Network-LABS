#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
image="${XDG_DATA_HOME:-$HOME/.local/share}/network-labs-node-features"
state="${XDG_STATE_HOME:-$HOME/.local/state}/network-labs-node-features"
case ${1:-help} in
setup)
    [[ $(uname -m) == x86_64 ]] || { echo 'Ubuntu x86_64 requis' >&2; exit 2; }
    packages=(curl ca-certificates python3)
    if [[ -z ${NETWORK_LABS_QEMU:-} ]]; then
        packages+=(qemu-system-x86 seabios)
    elif [[ ! -x $NETWORK_LABS_QEMU ]]; then
        echo 'NETWORK_LABS_QEMU doit désigner un exécutable QEMU.' >&2
        exit 2
    fi
    missing=()
    for p in "${packages[@]}"; do
        [[ $(dpkg-query -W -f='${Status}' "$p" 2>/dev/null || true) == 'install ok installed' ]] || missing+=("$p")
    done
    if (( ${#missing[@]} )); then sudo apt-get update && sudo apt-get install -y --no-install-recommends "${missing[@]}"; fi
    mkdir -p "$image"
    exec 9>"$image/setup.lock"
    flock 9
    build=$(mktemp -d "$image/build.XXXXXXXX")
    trap 'rm -rf -- "$build"' EXIT
    alpine=https://dl-cdn.alpinelinux.org/alpine/v3.22
    curl -fsSL --retry 3 "$alpine/main/x86_64/apk-tools-static-2.14.13-r0.apk" -o "$build/apk-tools.apk"
    curl -fsSL --retry 3 "$alpine/main/x86_64/alpine-keys-2.5-r0.apk" -o "$build/keys.apk"
    (cd "$build" && echo 'd78d2a9ebadc8179b3b9063c3316e948f594c833db51eaeabe67f1d044245527  apk-tools.apk' | sha256sum -c - &&
     echo '1069fa68769607690e46b0d689f1ad9b5e346be2752ece313685b4f29ec70e25  keys.apk' | sha256sum -c -)
    tar -xzOf "$build/apk-tools.apk" sbin/apk.static >"$build/apk"
    chmod +x "$build/apk"
    mkdir -p "$build/root/etc/apk/keys" "$build/packages"
    tar --warning=no-unknown-keyword -xzf "$build/keys.apk" -C "$build/root" --wildcards 'etc/apk/keys/*.pub'
    "$build/apk" --root "$build/root" --no-cache --initdb -X "$alpine/main" -X "$alpine/community" fetch --recursive --output "$build/packages" \
       alpine-baselayout busybox iproute2 iptables iptables-legacy frr strongswan openssl curl dnsmasq linux-virt kmod ca-certificates
    "$build/apk" --root "$build/root" verify "$build/packages/"*.apk
    python3 -m experiments.node_features.image "$build/packages" "$image"
    ;;
web|test|show|verify|apply|save)
    action=$1; shift
    exec python3 -m experiments.node_features "$action" --image "$image" --state "$state" "$@"
    ;;
*) echo 'Usage: bash node-features.sh {setup|web|test|show|verify|apply|save}' >&2; exit 2;;
esac
