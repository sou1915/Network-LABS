#!/usr/bin/env bash
# Ubuntu 24.04+; keep all downloads outside the project.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
assets="${XDG_DATA_HOME:-$HOME/.local/share}/network-labs-campus"
results="${XDG_STATE_HOME:-$HOME/.local/state}/network-labs-campus"
tarit="$assets/tarit-18a8e9d"
cape="$assets/capeos-a61c43c"
py=/usr/bin/python3

packages() {
    local missing=() pkg
    for pkg in "$@"; do
        if [[ $(dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null || true) != 'install ok installed' ]]; then
            missing+=("$pkg")
        fi
    done
    if (( ${#missing[@]} )); then
        sudo apt-get update
        sudo apt-get install -y --no-install-recommends "${missing[@]}"
    fi
}

source_at() (
    local dest=$1 url=$2 revision=$3 staged
    mkdir -p "$assets"
    exec 9>"$dest.lock"
    flock 9
    if [[ ! -d "$dest" ]]; then
        staged=$(mktemp -d "$assets/src.XXXXXXXX")
        trap 'rm -rf -- "$staged"' EXIT
        git -C "$staged" init -q
        git -C "$staged" fetch -q --depth 1 "$url" "$revision"
        git -C "$staged" checkout -q --detach FETCH_HEAD
        mv -T "$staged" "$dest"
    fi
    [[ $(git -C "$dest" rev-parse HEAD) == "$revision" ]] || { echo "Révision inattendue dans $dest" >&2; exit 1; }
)

args=(--tarit "$tarit" --capeos "$cape" --output "$results")
case ${1:-doctor} in
doctor)
    exec "$py" -m experiments.campus doctor "${args[@]}"
    ;;
reference)
    packages git ca-certificates iproute2 iputils-ping python3-jsonpath-ng python3-yaml
    source_at "$cape" https://gitlab.com/networkdoodles/capeos.git a61c43c02eebefdaf0dec82ad8e41a44d4a16e37
    mkdir -p "$results"
    exec sudo "$py" -m experiments.campus reference "${args[@]}"
    ;;
setup)
    [[ $(uname -m) == x86_64 && -c /dev/kvm && -c /dev/net/tun ]] || {
        echo 'Le mode Tarit exige Ubuntu x86_64, /dev/kvm et /dev/net/tun. Le mode reference fonctionne sans KVM.' >&2
        exit 2
    }
    packages ca-certificates curl git build-essential pkg-config libssl-dev e2fsprogs iproute2 util-linux skopeo umoci python3-jsonpath-ng
    if ! command -v docker >/dev/null; then packages docker.io; fi
    if ! command -v rustup >/dev/null; then
        if [[ -x "$HOME/.cargo/bin/rustup" ]]; then export PATH="$HOME/.cargo/bin:$PATH"; else packages rustup; fi
    fi
    rustup toolchain install 1.95.0 --profile minimal
    source_at "$tarit" https://github.com/instavm/tarit.git 18a8e9dfdeaf00492d1462475f805fe48abc24dd
    toolchain_bin=$(dirname -- "$(rustup which --toolchain 1.95.0 cargo)")
    PATH="$toolchain_bin:$PATH" make -C "$tarit" vmm
    sudo make -C "$tarit" guest "VMM=$tarit/vmm/target/release/vmm"
    sudo docker --host unix:///var/run/docker.sock pull ghcr.io/dkhenderson2/capeos-bolt:0.11.2
    "$py" -m experiments.campus doctor "${args[@]}"
    ;;
run)
    mkdir -p "$results"
    exec sudo "$py" -m experiments.campus run "${args[@]}"
    ;;
*) echo 'Usage: bash campus.sh {doctor|reference|setup|run}' >&2; exit 2;;
esac
