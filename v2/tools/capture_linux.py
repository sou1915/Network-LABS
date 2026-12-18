"""Capture what a real Ubuntu 24.04 prints, for the lab's Linux tests.

    sudo python3 tools/capture_linux.py [user password]

Run as root on Ubuntu 24.04 with iproute2, iputils-ping, iputils-tracepath, systemd
(networkd), systemd-resolved, netplan.io, sudo and command-not-found installed, and an
ordinary user in the sudo group (USER, PASSWORD: default ubuntu, ubuntu). It writes
tests/fixtures/linux_ubuntu.json: each command, who ran it, what it printed and its exit
status, with the versions of the packages that printed it.

Three network namespaces make the lab "PC — router — far host" of the tests:

    lpc  enp1s0 192.168.1.10/24 (networkd from a netplan file, systemd-resolved)
    lgw  gw0 192.168.1.1/24 (+ .53, a DNS server), gw1 10.2.2.1/24, forwarding, TTL 255
         as an IOS router; or networkd's DHCP server on gw0
    lfar eth0 10.2.2.10/24

networkd and resolved run in lpc's own mount namespace (their /run), with udev's database
faked (no udevd here) so that networkd configures the link. The links are veth pairs: `ip`
adds "@ifN" and "link-netns" to their names, which a network card does not have; the tests
remove them before comparing (tests/linux_fixtures.py).
"""

from __future__ import annotations

import json
import os
import pty
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import linux_cases as cases

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / 'tests' / 'fixtures' / 'linux_ubuntu.json'
PACKAGES = ('iproute2', 'iputils-ping', 'iputils-tracepath', 'systemd', 'systemd-resolved',
            'netplan.io', 'sudo', 'command-not-found', 'bash')
MACS = {'lpc': '00:e0:4c:12:34:56', 'gw0': '00:00:0c:aa:bb:01', 'gw1': '00:00:0c:aa:bb:02',
        'lfar': '00:e0:4c:65:43:21'}
STATIC = '''network:
  version: 2
  ethernets:
    enp1s0:
      addresses:
      - 192.168.1.10/24
{dns}      routes:
      - to: default
        via: 192.168.1.1
'''
DNS = '''      nameservers:
        addresses:
        - 192.168.1.53
'''
DHCP = 'network:\n  version: 2\n  ethernets:\n    enp1s0:\n      dhcp4: true\n'
DHCP_SERVER = '''[Match]
Name=gw0

[Network]
Address=192.168.1.1/24
DHCPServer=yes

[DHCPServer]
PoolOffset=100
PoolSize=20
EmitDNS=yes
DNS={dns}
'''
# networkd and resolved in a mount namespace of their own; then wait (sleep) for commands
START = '''set -e
mount -t tmpfs tmpfs /run/systemd
mkdir -p /run/udev && mount -t tmpfs tmpfs /run/udev && mkdir -p /run/udev/data
for i in $(ls /sys/class/net); do
  printf "I:1000000\\n" > /run/udev/data/n$(cat /sys/class/net/$i/ifindex)
done
mkdir -p /run/systemd/network /run/systemd/netif/links /run/systemd/netif/leases
mkdir -p /run/systemd/netif/lldp /run/systemd/resolve
cp {files}/*.network /run/systemd/network/ && chmod 644 /run/systemd/network/*.network
chown -R systemd-network:systemd-network /run/systemd/netif
chown systemd-resolve:systemd-resolve /run/systemd/resolve
: > {empty} && mount --bind {empty} /etc/resolv.conf
/usr/lib/systemd/systemd-networkd >/dev/null 2>&1 &
{resolved}
sleep {wait}
[ -e /run/systemd/resolve/stub-resolv.conf ] && mount --bind \\
  /run/systemd/resolve/stub-resolv.conf /etc/resolv.conf
echo ready
exec sleep 3600
'''
RESOLVED = '/usr/lib/systemd/systemd-resolved >/dev/null 2>&1 &'


def sh(command: str, check: bool = True) -> str:
    done = subprocess.run(command, shell=True, capture_output=True, text=True)
    if check and done.returncode:
        raise SystemExit(f'{command}: {done.stderr}')
    return done.stdout


def versions() -> dict[str, str]:
    lines = sh('dpkg-query -W ' + ' '.join(PACKAGES)).splitlines()
    return dict(line.split('\t') for line in lines)


# ---- the namespaces ----

def topology() -> None:
    for name in ('lpc', 'lgw', 'lfar'):
        sh(f'ip netns del {name}', check=False)
        sh(f'ip netns add {name}')
        sh(f'ip -n {name} link set lo up')
    sh('ip link add enp1s0 netns lpc type veth peer name gw0 netns lgw')
    sh('ip link add gw1 netns lgw type veth peer name eth0 netns lfar')
    for ns, link, mac in (('lpc', 'enp1s0', MACS['lpc']), ('lgw', 'gw0', MACS['gw0']),
                          ('lgw', 'gw1', MACS['gw1']), ('lfar', 'eth0', MACS['lfar'])):
        sh(f'ip -n {ns} link set {link} address {mac} up')
    sh('ip -n lgw addr add 10.2.2.1/24 dev gw1')
    sh('ip -n lfar addr add 10.2.2.10/24 dev eth0')
    sh('ip -n lfar route add default via 10.2.2.1')
    sh('ip netns exec lgw sysctl -qw net.ipv4.ip_forward=1 net.ipv4.ip_default_ttl=255')


def router(dhcp: str | None) -> list[subprocess.Popen]:
    """lgw as the PC's router: fixed addresses and a DNS server, or networkd's DHCP server
    offering DNS server DHCP."""
    if dhcp is None:
        sh('ip -n lgw addr add 192.168.1.1/24 dev gw0')
        sh('ip -n lgw addr add 192.168.1.53/24 dev gw0')
        return [subprocess.Popen(['ip', 'netns', 'exec', 'lgw', sys.executable, '-I',
                                  str(HERE / 'linux_dns.py'), '192.168.1.53'])]
    files = Path(tempfile.mkdtemp())
    (files / 'gw0.network').write_text(DHCP_SERVER.format(dns=dhcp))
    return [daemons('lgw', files, resolved=False)]


def daemons(ns: str, files: Path, resolved: bool = True, wait: int = 4) -> subprocess.Popen:
    script = START.format(files=files, empty=files / 'empty', wait=wait,
                          resolved=RESOLVED if resolved else '')
    process = subprocess.Popen(['ip', 'netns', 'exec', ns, 'unshare', '-m', 'sh', '-c', script],
                               stdout=subprocess.PIPE, text=True)
    if process.stdout.readline().strip() != 'ready':
        raise SystemExit(f'networkd did not start in {ns}')
    return process


def netplan(text: str) -> Path:
    """networkd's files for the netplan file TEXT, as `netplan generate` writes them."""
    root = Path(tempfile.mkdtemp())
    (root / 'etc' / 'netplan').mkdir(parents=True)
    path = root / 'etc' / 'netplan' / '50-cloud-init.yaml'
    path.write_text(text)
    path.chmod(0o600)
    subprocess.run(['netplan', 'generate', '--root-dir', str(root)], capture_output=True)
    return root / 'run' / 'systemd' / 'network'


# ---- running commands ----

class Pc:
    """Commands in lpc, inside the mount namespace of its networkd and resolved."""

    def __init__(self, process: subprocess.Popen, user: str, password: str) -> None:
        self.pid = process.pid  # ip netns exec, unshare and sh each exec the next
        self.user = user
        self.password = password
        self.cases: list[dict] = []

    def enter(self, as_user: bool) -> list[str]:
        prefix = ['nsenter', '-t', str(self.pid), '-m', '-n', '--']
        if as_user:
            return prefix + ['su', '--pty', self.user, '-c']
        return prefix + ['sh', '-c']

    def run(self, name: str | None, command: str, user: bool = False) -> None:
        """Run COMMAND; keep its output under NAME (None: a step, not kept)."""
        done = subprocess.run(self.enter(user) + [command], capture_output=True, text=True,
                              env={'LANG': 'C.UTF-8', 'PATH': os.environ['PATH']},
                              stdin=subprocess.DEVNULL, timeout=60)
        if name is not None:
            self.keep(name, command, user, done.stdout + done.stderr, done.returncode)
        print(name, done.returncode, file=sys.stderr, flush=True)

    def keep(self, name: str, command: str, user: bool, output: str, status: int) -> None:
        output = output.replace('\r\n', '\n')
        self.cases.append({'name': name, 'command': command, 'user': user,
                           'output': output, 'status': status})

    def typed(self, name: str, command: str, answers: list[str]) -> None:
        """COMMAND as the user, on a terminal, typing ANSWERS (passwords) as asked."""
        pid, fd = pty.fork()
        if pid == 0:
            os.execvp('nsenter', self.enter(True) + [command + '; echo "status=$?"'])
        output = b''
        for answer in answers:  # each when sudo asks, however long it takes to (PAM's delay)
            output += _read(fd, 30, _asking)
            os.write(fd, answer.encode() + (b'' if answer < ' ' else b'\n'))
        output += _read(fd, 60)  # until the command ends
        if os.waitpid(pid, os.WNOHANG) == (0, 0):  # still asking: stop it
            os.kill(pid, 9)
            os.waitpid(pid, 0)
        text = output.decode().replace('\r\n', '\n')
        if 'status=' not in text:  # a signal ended the shell too (Ctrl+C)
            self.keep(name, command, True, text, -1)
            return
        text, _, status = text.rpartition('status=')
        self.keep(name, command, True, text, int(status.strip() or 0))


def _asking(data: bytes) -> bool:
    """Whether DATA ends with sudo's question: "[sudo] password for ubuntu: "."""
    return b'password for ' in data and data.endswith(b': ')


def _read(fd: int, seconds: float, done=lambda data: False) -> bytes:
    """What the terminal FD prints until DONE(it) holds, the command ends or SECONDS pass."""
    data, end = b'', time.time() + seconds
    while time.time() < end and not done(data):
        if select.select([fd], [], [], 0.2)[0]:
            chunk = _chunk(fd)
            if not chunk:
                break
            data += chunk
    return data


def _chunk(fd: int) -> bytes:
    try:
        return os.read(fd, 4096)
    except OSError:  # the command ended: the terminal is gone
        return b''


# ---- the cases ----

def static(pc: Pc) -> None:
    sh('ip -n lgw route add blackhole 10.7.0.0/16')  # dropped without a word (cases.MORE)
    for name, command in cases.STATIC + cases.MORE + cases.ERRORS:
        pc.run(name, command)
    for name, command in cases.AS_USER:
        pc.run(name, command, user=True)
    link_changes(pc)
    by_hand(pc)
    commands_not_found(pc)
    sudo(pc)


def link_changes(pc: Pc) -> None:
    """Down by hand, then up again (networkd still runs); then the cable's far end down."""
    pc.run(None, 'ip link set enp1s0 down')
    pc.run('ip_a_down', 'ip a')
    pc.run('ip_r_down', 'ip r')
    pc.run('ping_down', 'ping -c 1 10.2.2.10')
    pc.run('tracepath_down', 'tracepath -n 10.2.2.10')
    pc.run('route_get_down', 'ip route get 10.2.2.10')
    pc.run(None, 'ip link set enp1s0 up; sleep 3')
    pc.run('ip_r_up_again', 'ip r')
    sh('ip -n lgw link set gw0 down')
    time.sleep(2)
    pc.run('ip_a_no_carrier', 'ip a')
    pc.run('ip_r_no_carrier', 'ip r')
    sh('ip -n lgw link set gw0 up')
    time.sleep(3)
    pc.run('ip_r_carrier_back', 'ip r')


def by_hand(pc: Pc) -> None:
    """The address and the default route typed with `ip` on an emptied card."""
    pc.run(None, 'ip addr flush dev enp1s0')
    pc.run('ip_a_flushed', 'ip a')
    pc.run('ip_r_flushed', 'ip r')
    pc.run(None, 'ip addr add 192.168.1.10/24 dev enp1s0')
    pc.run('ip_a_manual', 'ip a')
    pc.run('ip_r_manual', 'ip r')
    pc.run(None, 'ip route add default via 192.168.1.1')
    pc.run('ip_r_manual_default', 'ip r')
    pc.run(None, 'ip link set enp1s0 down; ip link set enp1s0 up; sleep 3')
    pc.run('manual_ip_a_up_again', 'ip a')
    pc.run('manual_ip_r_up_again', 'ip r')
    pc.run(None, 'ip addr add 192.168.1.10/24 dev enp1s0 2>/dev/null; '
           'ip route add default via 192.168.1.1 2>/dev/null; true')
    sh('ip -n lgw link set gw0 down')
    time.sleep(2)
    pc.run('manual_ip_a_no_carrier', 'ip a')
    pc.run('manual_ip_r_no_carrier', 'ip r')
    pc.run('manual_ping_no_carrier', 'ping -c 1 -W 1 10.2.2.10')
    sh('ip -n lgw link set gw0 up')
    time.sleep(3)
    pc.run('manual_ip_a_carrier_back', 'ip a')
    pc.run('manual_ip_r_carrier_back', 'ip r')


def commands_not_found(pc: Pc) -> None:
    """What an interactive bash prints for a command that is not installed: its
    command_not_found_handle (/etc/bash.bashrc) runs command-not-found, with the system's
    Python (the one apt_pkg is built for)."""
    python = sh('for p in /usr/bin/python3 /usr/bin/python3.12; do $p -c "import apt_pkg" '
                '2>/dev/null && echo $p && break; done').strip()
    for word in ('traceroute', 'ifconfig', 'netstat', 'route', 'arp', 'tracert', 'ipconfig',
                 'xyzzy', 'pnig', 'tracpath'):  # the last two: one letter from a command
        pc.run(f'cnf_{word}', f'{python} /usr/lib/command-not-found -- {word}', user=True)
    for word in ('ifconfig', 'tracert'):  # root is told `apt install`, without sudo
        pc.run(f'cnf_root_{word}', f'{python} /usr/lib/command-not-found -- {word}')


def sudo(pc: Pc) -> None:
    pc.run(None, f'rm -rf /run/sudo/ts/{pc.user} /home/{pc.user}/.sudo_as_admin_successful')
    pc.typed('bash_hint', 'bash -i -c true', [])  # before the first sudo that works
    pc.typed('sudo_wrong', 'sudo -k; sudo ip link set enp1s0 up', ['wrong1', 'wrong2', 'wrong3'])
    # the second sudo asks nothing: the first one's timestamp holds for this terminal
    pc.typed('sudo_right', 'sudo -k; sudo ip -br link show enp1s0; sudo ip -br link show lo',
             ['wrong1', pc.password])
    pc.typed('sudo_usage', 'sudo', [])
    pc.typed('sudo_not_found', 'sudo -k; sudo nosuchcmd', [pc.password])
    pc.typed('sudo_ctrl_c', 'sudo -k; sudo true', ['\x03'])


def scenario(cases: list, netplan_text: str, dhcp: str | None, steps, user, password) -> None:
    topology()
    helpers = router(dhcp)
    files = netplan(netplan_text)
    (files / 'empty').touch()
    pc_process = daemons('lpc', files, wait=8 if dhcp else 4)
    pc = Pc(pc_process, user, password)
    try:
        steps(pc)
    finally:
        for process in helpers + [pc_process]:
            subprocess.run(['pkill', '-P', str(process.pid)])
            process.kill()
    cases += pc.cases


def main() -> None:
    if os.geteuid() != 0 or not shutil.which('netplan'):
        raise SystemExit(__doc__)
    user, password = (sys.argv[1:] + ['ubuntu', 'ubuntu'][len(sys.argv[1:]):])[:2]
    cases: list[dict] = []
    try:
        scenario(cases, STATIC.format(dns=DNS), None, static, user, password)
        scenario(cases, STATIC.format(dns=''), None, lambda pc: (
            pc.run('nodns_ping_name', 'ping -c 1 pc2.lab.test'),
            pc.run('nodns_tracepath', 'tracepath 10.2.2.10')), user, password)
        scenario(cases, DHCP, '192.168.1.1', lambda pc: (
            pc.run('dhcp_ip_a', 'ip a'), pc.run('dhcp_ip_r', 'ip r')), user, password)
        scenario(cases, DHCP, '8.8.8.8', lambda pc: pc.run('dhcp_far_dns_ip_r', 'ip r'),
                 user, password)
    finally:  # a scenario that fails leaves no namespace (nor its links) behind
        for name in ('lpc', 'lgw', 'lfar'):
            sh(f'ip netns del {name}', check=False)
    data = {'captured': time.strftime('%Y-%m-%d'), 'versions': versions(),
            'kernel': os.uname().release, 'macs': MACS, 'cases': cases}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n')
    print(f'{len(cases)} cases written to {OUT}')


if __name__ == '__main__':
    main()
