"""What a real Ubuntu Server 24.04 printed (fixtures/linux_ubuntu.json, written by
tools/capture_linux.py), made comparable with what the lab prints.

Only the capture is changed, and always the same way (`expected`):
- its links are veth pairs: `ip` adds "@ifN" and "link-netns lgw" to their names, which a
  network card does not have; a veth has no queue (qdisc noqueue) where Ubuntu gives a card
  fq_codel (net.core.default_qdisc);
- its MAC addresses and the address its DHCP server gave are the lab's own.

Then on both sides (`masked`): the times measured, and the lifetimes of a DHCP address,
which go down as time passes. Where the kernel lists in the order of its hash tables
(neighbours) or command-not-found in the order of a Python set (its suggestions), the lines
are compared as a set (`lines`).
"""

from __future__ import annotations

import json
import re
from ipaddress import IPv4Interface, IPv4Network
from pathlib import Path

from dns_server import DnsServer
from helpers import cable, ip, pc, router_port

from netlabs.lab import Lab
from netlabs.vendors.linux.system import LinuxSystem

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'linux_ubuntu.json'
DATA = json.loads(FIXTURE.read_text())
CASES = {case['name']: case for case in DATA['cases']}
LEASE = '192.168.1.119'  # the address networkd's DHCP server gave in the capture

TIMES = [
    (re.compile(r'time=\d+(\.\d+)? ms'), 'time=T ms'),  # ping's echo lines
    (re.compile(r', time \d+ms'), ', time Tms'),  # its statistics
    (re.compile(r'rtt min/avg/max/mdev = [\d./]+ ms'), 'rtt min/avg/max/mdev = R ms'),
    (re.compile(r' *\d+\.\d{3}ms'), ' Tms'),  # tracepath's column
    (re.compile(r'valid_lft \d+sec preferred_lft \d+sec'), 'valid_lft Lsec preferred_lft Lsec'),
]


def masked(text: str) -> str:
    for pattern, mask in TIMES:
        text = pattern.sub(mask, text)
    return text


def expected(name: str, macs: dict[str, str], lease: str | None = None) -> str:
    """The capture's output for case NAME, as the lab's card and peers would make it. MACS
    maps the capture's devices (lpc, gw0, lfar, and dns for the DNS server's neighbour line)
    to the lab's MAC addresses."""
    text = CASES[name]['output']
    text = re.sub(r'@if\d+ ', lambda match: ' ' * len(match.group()), text)  # ip -br
    text = re.sub(r'@if\d+', '', text).replace(' link-netns lgw', '')
    text = re.sub(r'(enp1s0: <[^>]*> mtu \d+ qdisc )noqueue', r'\1fq_codel', text)
    capture = DATA['macs']
    if 'dns' in macs:  # the capture's DNS server was an address of the router's
        text = re.sub(rf'(192\.168\.1\.53 (dev enp1s0 )?lladdr ){capture["gw0"]}',
                      rf'\g<1>{macs["dns"]}', text)
    for device, mac in capture.items():
        text = text.replace(mac, macs.get(device, mac))
    if lease is not None:
        text = text.replace(LEASE, lease)
    return text


def lines(text: str) -> list[str]:
    return sorted(text.splitlines())


class Bash:
    """A terminal on a lab Ubuntu server, as the student types in it."""

    def __init__(self, lab, name: str, system: LinuxSystem | None = None) -> None:
        self.lab = lab
        self.system = system or LinuxSystem(lab.devices[name])
        self.session = self.system.session()
        self.greeting = self.session.start().text

    def run(self, line: str) -> str:
        """What LINE prints, to its end ('a; b' runs a, then b, as bash does)."""
        return ''.join(self._one(each) for each in line.split('; '))

    def _one(self, line: str) -> str:
        if line.startswith('sleep '):
            self.lab.run(float(line.split()[1]))
            return ''
        reply = self.session.execute(line)
        text = reply.text
        if reply.job is not None:  # the terminal ends a job's output with a newline
            assert self.lab.run_while(lambda: not reply.job.done, 120), f'{line} goes on'
            text += reply.job.take() + '\n'
        return text

    def typed(self, line: str, answers: list[str]) -> str:
        """The screen after LINE, answering what it asks (a password, or '\\x03' for Ctrl+C):
        a question, then Enter (the terminal's newline), then what follows."""
        answers, screen = list(answers), ''
        for each in line.split('; '):
            screen += self._one(each)
            while self.session.asking and answers:
                answer = answers.pop(0)
                screen += self.session.prompt() + '\n'
                if answer == '\x03':
                    screen += self.session.interrupt().text
                else:
                    screen += self._one(answer)
        return screen

    def root(self, password: str) -> None:
        """`sudo -i`: root's shell, where the capture typed its commands."""
        self.run('sudo -i')
        self.run(password)


def server_lab(dns: str | None = '192.168.1.53', dhcp: str | None = None,
               reverse: bool = False):
    """tools/capture_linux.py's lab: the server vm on a switch with the router R1 and the DNS
    server DNS (which knows pc2.lab.test, and its address's name if REVERSE), the far host
    behind R1. DHCP: R1 gives the server its address, with that DNS server."""
    lab = Lab()
    router = lab.add('cisco-2911', 'R1')
    router_port(router, 'GigabitEthernet0/0', '192.168.1.1/24')
    router_port(router, 'GigabitEthernet0/1', '10.2.2.1/24')
    lab.add('cisco-2960', 'SW1')
    server = lab.add('ubuntu-server', 'vm')
    far = lab.add('ubuntu-server', 'far')
    far.configure(IPv4Interface('10.2.2.10/24'), ip('10.2.2.1'))
    names = pc(lab, 'DNS', '192.168.1.53/24', '192.168.1.1')
    DnsServer(names, {'pc2.lab.test': '10.2.2.10'}, reverse=reverse)
    if dhcp is not None:
        pool = router.dhcp.pool('LAN')
        router.dhcp.set_network(pool, IPv4Network('192.168.1.0/24'))
        pool.options['default-router'] = [ip('192.168.1.1')]
        pool.options['dns-server'] = [ip(dhcp)]
    else:
        server.configure(IPv4Interface('192.168.1.10/24'), ip('192.168.1.1'),
                         ip(dns) if dns else None)
    cable(lab, 'vm', 'enp1s0', 'SW1', 'FastEthernet0/1')
    cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
    cable(lab, 'DNS', names.nic.name, 'SW1', 'FastEthernet0/2')
    cable(lab, 'far', 'enp1s0', 'R1', 'GigabitEthernet0/1')
    lab.run(40)  # the switch's ports forward
    macs = {'lpc': str(server.nic.mac), 'gw0': str(router.ports['GigabitEthernet0/0'].mac),
            'dns': str(names.nic.mac)}
    return lab, server, macs
