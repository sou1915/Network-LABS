#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
image="${FUSION_IMAGE:-${XDG_DATA_HOME:-$HOME/.local/share}/network-labs-fusion}"
export PYTHONPATH="$PWD:$PWD/v2"
export FUSION_IMAGE="$image"
case ${1:-studio} in
setup)
    [[ $(uname -m) == x86_64 ]] || { echo 'Ubuntu x86_64 requis' >&2; exit 2; }
    packages=(curl ca-certificates python3 python3-tk)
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
    curl -fsSL --retry 3 "$alpine/main/x86_64/apk-tools-static-2.14.14-r0.apk" -o "$build/apk-tools.apk"
    curl -fsSL --retry 3 "$alpine/main/x86_64/alpine-keys-2.5-r0.apk" -o "$build/keys.apk"
    (cd "$build" && echo 'f2d3e4815cb92e3be16e0fed045e183f02536eb3cfef0c54cab37b077117f559  apk-tools.apk' | sha256sum -c - &&
     echo '1069fa68769607690e46b0d689f1ad9b5e346be2752ece313685b4f29ec70e25  keys.apk' | sha256sum -c -)
    tar --warning=no-unknown-keyword -xzOf "$build/apk-tools.apk" sbin/apk.static >"$build/apk"
    chmod +x "$build/apk"
    mkdir -p "$build/root/etc/apk/keys" "$build/packages"
    tar --warning=no-unknown-keyword -xzf "$build/keys.apk" -C "$build/root" --wildcards 'etc/apk/keys/*.pub'
    "$build/apk" --root "$build/root" --no-cache -X "$alpine/main" -X "$alpine/community" fetch --recursive --output "$build/packages" \
       alpine-baselayout busybox iproute2 iptables iptables-legacy frr linux-virt kmod nftables dnsmasq darkhttpd bind-tools curl
    "$build/apk" --root "$build/root" verify "$build/packages/"*.apk
    python3 -m fusion.image "$build/packages" "$image"
    ;;
studio|gui|check|compare)
    action=${1:-studio}
    if (( $# )); then shift; fi
    exec python3 -m fusion "$action" "$@"
    ;;
*) echo 'Usage: bash fusion.sh {setup|studio|gui|check|compare} [options]' >&2; exit 2;;
esac
