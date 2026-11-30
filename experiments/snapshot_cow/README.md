# Firecracker switch clones

This experiment compares independent cold boots with full-snapshot restores of a two-port Network LABS switch. The baseline is upstream commit `ddbed54a4a810782444c0101882ef5148b0897bc`. All experiment code lives here. The desktop and its normal launch path continue to use the upstream runtime.

## What runs

The benchmark builds the project's BusyBox ext4 image with its existing vsock agent. A separate init entry point opens the serial console, syncs the disk and waits for an identity before enabling networking. Firecracker pauses this template and writes the vCPU/device state and memory. The runner stops it and preserves the matching disk at the same point.

Every restored VMM privately maps the same memory file. Each has a private writable disk, working directory, vsock socket, serial console and network namespace. The runner attempts a filesystem reflink for each disk and records when a full copy was required. After boot or resume, the runner supplies the switch hostname, two port MACs and fresh random input. The project's guest agent configures its Linux bridge and VLANs.

The template is built specifically for the benchmark. Snapshotting duplicates other kernel state, including the boot ID. Mixing new input into the guest RNG and setting the interface identities are limited to this experiment. General-purpose vendor guests, saved credentials and independently trusted tenants need a separate cloning design.

## Run on Linux x86-64 with KVM

From the repository root, use Python 3.12 or later, Firecracker 1.10.1 and the Network LABS guest kernel with bridge VLAN filtering. The host needs static BusyBox, iproute2, iputils-ping, e2fsprogs, util-linux and a static C toolchain. Run on a disposable benchmark machine with enough RAM and disk for the requested count. The harness creates isolated network namespaces and drops the VMM to an unprivileged UID. Its temporary files and namespaces are released on normal completion and Python exceptions.

```sh
python3 -m unittest experiments.snapshot_cow.test_experiment -v
sudo python3 -m experiments.snapshot_cow.benchmark \
  --kernel /path/to/vmlinux-5.10.223-network-labs --count 2 --output cow-2.json
sudo python3 -m experiments.snapshot_cow.benchmark \
  --kernel /path/to/vmlinux-5.10.223-network-labs --count 20 --output cow-20.json
```

The manual GitHub Actions workflow **Snapshot CoW switch experiment** also accepts 2 or 20 switches, fetches the project's checksum-pinned binary and kernel, and uploads the measured JSON after success.

## Reading the comparison

Both cohorts run sequential launches of the same 1-vCPU, 128-MiB switch configuration. Each switch starts with two access ports on VLAN 10. Every successful ping traverses both guest ports between separate Linux namespaces. The runner moves SW1's second port to VLAN 20, verifies ping loss there, checks successful pings through every sibling, restores VLAN 10 and checks recovery. After shutdown it reads each switch's identity back from its private disk and verifies the hashes of the shared template.

- `first_ping_seconds` and `all_ping_seconds` include private disk setup, VMM launch, guest configuration and data-plane readiness. Host fabric setup and image/template creation are outside this interval. Template creation time is reported independently.
- `total_vmm_pss_kib` is the sum of proportional memory for the live VMM processes, sampled after the last successful baseline ping. Host namespace memory, page cache outside the VMMs and peak consumption are outside this measurement.
- `snapshot_mappings` identifies the exact backing inode in each restored process, requires a private writable mapping covering the whole snapshot and reports resident shared pages for that mapping in KiB.
- Cold runs precede clone runs. Page cache state, traffic and host load can influence timings. Repeat on the same hardware before drawing performance conclusions.

## Review status

The ext4 build, disk separation, Linux private mappings, metric parsing, switch declarations and existing guest image/control tests passed locally. Ten Firecracker API requests were checked against the v1.10.1 schema. The authoring machine had no KVM device. Restored switch traffic, VLAN isolation across guests and the 2/20-switch performance figures still require a real KVM run.
