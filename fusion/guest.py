"""One ephemeral Linux guest. Private Unix socket pairs, no TAP, host NIC or user NAT."""

import os
import select
import shutil
import socket
import struct
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path

from . import policy, wire


class Guest:
    initrd = "initrd.gz"
    memory_mib = 352

    def __init__(self, ports, cancelled, *, bridge=False):
        self.bridge = bridge
        self.forwarded = {}
        self.ports = ports
        self.cancelled = cancelled
        self.resources = ExitStack()
        self.serial = b""
        self.buffers = {}
        self.frames = []
        self.ignored = 0
        self.tap = None
        self.relay = {}  # private router-to-router links carry every protocol unchanged

    def __enter__(self):
        try:
            self.boot()
            return self
        except BaseException:
            self.resources.close()
            raise

    def __exit__(self, *args):
        self.resources.close()

    def boot(self):
        binary = os.getenv("NETWORK_LABS_QEMU") or shutil.which("qemu-system-x86_64")
        image = Path(
            os.environ.get(
                "FUSION_IMAGE", Path.home() / ".local/share/network-labs-fusion"
            )
        )
        if not binary or not all(
            (image / name).is_file() for name in (self.initrd, "vmlinuz")
        ):
            raise RuntimeError(
                "QEMU ou image Linux absente. Exécutez bash fusion.sh setup"
            )
        kvm = os.access("/dev/kvm", os.R_OK | os.W_OK)
        self.engine = "QEMU/KVM" if kvm else "QEMU/TCG"
        args = [
            binary,
            "-machine",
            "pc,accel=" + ("kvm" if kvm else "tcg"),
            "-cpu",
            "host" if kvm else "max",
            "-smp",
            "1",
            "-m",
            str(self.memory_mib),
            "-nodefaults",
            "-display",
            "none",
            "-serial",
            "stdio",
            "-monitor",
            "none",
            "-no-reboot",
            "-kernel",
            str(image / "vmlinuz"),
            "-initrd",
            str(image / self.initrd),
            "-append",
            "console=ttyS0 quiet panic=-1 rdinit=/init ipv6.disable_ipv6=1",
        ]
        for flag, key in [
            ("-L", "NETWORK_LABS_QEMU_DATA"),
            ("-bios", "NETWORK_LABS_BIOS"),
        ]:
            if os.getenv(key):
                args += [flag, os.environ[key]]
        self.links = {}
        with ExitStack() as child:
            fds = []
            for i, port in enumerate(dict.fromkeys(iface.port for iface in self.ports)):
                host, guest = socket.socketpair()
                self.resources.enter_context(host)
                child.enter_context(guest)
                host.settimeout(1)
                self.links[port] = host
                self.buffers[host] = bytearray()
                fds.append(guest.fileno())
                args += [
                    "-netdev",
                    f"socket,id=n{i},fd={guest.fileno()}",
                    "-device",
                    f"virtio-net-pci,netdev=n{i},addr={4 + i},mac={port.mac},romfile=",
                ]
            self.proc = subprocess.Popen(
                args,
                pass_fds=fds,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=0,
            )
            self.resources.callback(self.stop)
        self.kernel = self.read_until("BOOT ", 100)[-1][5:]
        try:
            self.read_until(
                "FUSION3-BRIDGE-SERVICES-ORDERED" if self.bridge else "FUSION3", 3
            )
        except RuntimeError as error:
            if self.cancelled.is_set():
                raise
            raise RuntimeError(
                "Image Linux incompatible. Relancez bash fusion.sh setup"
            ) from error
        self.configure()

    def configure(self):
        if self.bridge:
            self.write("bridge")
            self.addresses = self.read_until("READY")
            members = {
                line.split()[1].rstrip(":")
                for line in self.addresses
                if " master br0 " in line
            }
            if (
                members != {"eth0", "eth1"}
                or "BRIDGE 1" not in self.addresses
                or any(
                    " inet " in line and line.split()[1] != "lo"
                    for line in self.addresses
                )
            ):
                raise RuntimeError(f"Pont Linux incomplet · {self.addresses}")
            return
        self.write(str(len(self.ports)))
        for iface in self.ports:
            self.write(f"{iface.parent} {iface.vlan or 0} {iface.address}")
        self.addresses = self.read_until("READY")
        for iface in self.ports:
            if not any(
                line.split()[1].split("@")[0] == iface.linux
                and f"inet {iface.address} " in line
                for line in self.addresses
                if len(line.split()) >= 4
            ):
                raise RuntimeError(f"{iface.linux} address mismatch: {self.addresses}")

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()

    def write(self, data):
        self.proc.stdin.write((data + "\n").encode())

    def read_until(self, marker, seconds=12, *, pump=None):
        deadline = time.monotonic() + seconds
        lines = []
        while time.monotonic() < deadline and not self.cancelled.is_set():
            if b"\n" not in self.serial:
                if pump:
                    pump(0.003)
                if not select.select([self.proc.stdout], [], [], 0 if pump else 0.1)[0]:
                    continue
                chunk = self.proc.stdout.read(4096)
                if not chunk:
                    break
                self.serial += chunk
                continue
            line, self.serial = self.serial.split(b"\n", 1)
            text = line.decode(errors="replace").strip()
            if text.startswith(marker):
                if marker.startswith("FUSION3"):
                    self.wan_live = "-LIVE-WAN-" in text
                    self.live_capable = "-LIVE" in text
                    self.vlan_switch = "-SWITCH-" in text
                    self.multi_routing = "-MULTI-" in text
                    self.custom_ospf = text.endswith("-OSPF")
                return lines + ([text] if marker == "BOOT " else [])
            lines.append(text)
        raise RuntimeError(
            "Console Linux interrompue · " + marker + " " + " ".join(lines[-4:])
        )

    def apply(self, src, dst, action, *, pump=None):
        decision, chain, rules = policy.compile_policy(
            src, dst, action, "br0" if self.bridge else self.ports[0].linux
        )
        self.write("policy\n" + rules)
        listing = self.read_until("APPLIED", pump=pump)
        policy.verify(chain, listing)
        return decision, listing

    def hits(self, *, pump=None):
        self.write("counters")
        lines = self.read_until("COUNTED", pump=pump)
        matched = [
            line.split()
            for line in lines
            if len(line.split()) >= 4 and line.split()[3] == "icmp"
        ]
        if len(matched) != 1:
            raise RuntimeError(f"Compteur ICMP absent · {lines}")
        return int(matched[0][0])

    def receive(self, frame, port):
        raw = wire.encode(frame)
        self.links[port].sendall(struct.pack("!I", len(raw)) + raw)
        self.frames.append((time.time_ns(), raw))

    def pump(self, timeout):
        if self.cancelled.is_set():
            raise RuntimeError("Comparaison arrêtée")
        ready = select.select(list(self.buffers), [], [], timeout)[0]
        for port, sock in self.links.items():
            if sock not in ready:
                continue
            chunk = sock.recv(65536)
            if not chunk:
                raise RuntimeError("Lien Linux interrompu")
            buf = self.buffers[sock]
            buf.extend(chunk)
            while len(buf) >= 4:
                (size,) = struct.unpack_from("!I", buf)
                if not 14 <= size <= 65535:
                    raise RuntimeError("Trame QEMU invalide")
                if len(buf) < 4 + size:
                    break
                raw = bytes(buf[4 : 4 + size])
                del buf[: 4 + size]
                self.frames.append((time.time_ns(), raw))
                if self.tap:
                    self.tap(port, self.frames[-1])
                if self.bridge:
                    self.forwarded[len(self.frames)] = (
                        "eth0" if port is self.ports[0].port else "eth1"
                    )
                if port in self.relay:
                    peer = self.relay[port]
                    if peer is not None:
                        peer.sendall(struct.pack("!I", len(raw)) + raw)
                    continue
                frame = wire.decode(raw)
                if frame is None:
                    self.ignored += 1
                else:
                    port.send(frame)
