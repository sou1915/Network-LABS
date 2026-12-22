"""Small builders shared by the tests."""

from __future__ import annotations

import os
import socket
import tempfile
import threading
import time
import unittest
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path

from netlabs.devices.apps import Ping, Traceroute
from netlabs.lab import Lab
from netlabs.net.packets import PROTO_UDP, Ipv4, Udp
from netlabs.world.probes import (EXCEEDED, REPLY, TIMEOUT, UNREACHABLE, Answer, Prober,
                                  Unsupported, World)

# The workbench's settings (its theme), for the tests: a file of their own, never the user's.
SETTINGS = tempfile.TemporaryDirectory(prefix='netlabs-settings-')
os.environ['NETLABS_SETTINGS'] = str(Path(SETTINGS.name) / 'settings.json')


def ip(text: str) -> IPv4Address:
    return IPv4Address(text)


def datagram(src: str, dst: str = '10.9.9.9', sport: int = 1024, dport: int = 53) -> Ipv4:
    """A UDP packet from SRC to DST, as an access list sees it."""
    return Ipv4(ip(src), ip(dst), PROTO_UDP, Udp(sport, dport))


def pc(lab: Lab, name: str, address: str, gateway: str | None = None):
    device = lab.add('pc', name)
    device.configure(IPv4Interface(address), ip(gateway) if gateway else None)
    return device


def cable(lab: Lab, a: str, a_port: str, b: str, b_port: str):
    return lab.plug(lab.port(a, a_port), lab.port(b, b_port))


def router_port(router, port: str, address: str) -> None:
    router.set_address(port, IPv4Interface(address))
    router.ports[port].shutdown = False


def ping(lab: Lab, device, dst: str, **options) -> str:
    """The outcome of each echo, as IOS marks them: ! reply, . timeout, U unreachable..."""
    marks = {'reply': '!', 'timeout': '.', 'no-route': '.', 'unreachable': 'U',
             'ttl-exceeded': '&', 'host-unreachable': 'H'}
    if device.kind == 'pc':  # Windows: 32 bytes, 4 s timeout, one echo a second
        defaults = {'data': 32, 'timeout': 4_000_000, 'interval': 1_000_000, 'count': 4,
                    'wait_on_failure': False}
        options = {**defaults, **options}
    job = Ping(device.stack, ip(dst), **options).start()
    assert lab.run_while(lambda: not job.done), 'ping did not finish'
    return ''.join(marks[probe.outcome] for probe in job.probes)


def trace(lab: Lab, device, dst: str, **options) -> list[str]:
    """Each hop's answering address (or * when every probe timed out)."""
    hops = []

    def hop(number, probes):
        sources = {str(p.source) for p in probes if p.source is not None}
        hops.append(sources.pop() if len(sources) == 1 else '*' if not sources else '?')

    job = Traceroute(device.stack, ip(dst), on_hop=hop, **options).start()
    assert lab.run_while(lambda: not job.done), 'traceroute did not finish'
    return hops


def two_lans(lab: Lab):
    """PC1 - SW1 - R1 - SW2 - PC2, on 192.168.1.0/24 and 192.168.2.0/24."""
    pc(lab, 'PC1', '192.168.1.10/24', '192.168.1.1')
    pc(lab, 'PC2', '192.168.2.10/24', '192.168.2.1')
    lab.add('cisco-2960', 'SW1')
    lab.add('cisco-2960', 'SW2')
    router = lab.add('cisco-2911', 'R1')
    cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
    cable(lab, 'PC2', 'Ethernet', 'SW2', 'FastEthernet0/1')
    cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
    cable(lab, 'R1', 'GigabitEthernet0/1', 'SW2', 'GigabitEthernet0/1')
    router_port(router, 'GigabitEthernet0/0', '192.168.1.1/24')
    router_port(router, 'GigabitEthernet0/1', '192.168.2.1/24')
    return router


class Console:
    """An IOS console as the student uses it."""

    def __init__(self, lab: Lab, name: str) -> None:
        from netlabs.vendors.ios.system import IosSystem
        self.lab = lab
        self.system = IosSystem(lab.devices[name])
        self.session = self.system.session()
        self.session.start()

    def type(self, *lines: str) -> str:
        """Type LINES, one after the other; returns what the last one printed (a ping is run
        to its end)."""
        text = ''
        for line in lines:
            reply = self.session.execute(line)
            text = reply.text
            if reply.job is not None:  # the terminal puts a newline after a first part
                assert self.lab.run_while(lambda: not reply.job.done), 'command did not finish'
                text += ('\n' if text else '') + reply.job.take()
        return text

    def prompt(self) -> str:
        return self.session.prompt()

    def log(self) -> list[str]:
        return self.session.take_log()


class Cmd:
    """A Command Prompt window on a Windows PC, as the student uses it."""

    def __init__(self, lab: Lab, name: str, language: str = 'fr') -> None:
        from netlabs.vendors.windows.system import WindowsSystem
        self.lab = lab
        self.session = WindowsSystem(lab.devices[name], language).session()

    def type(self, *lines: str) -> str:
        """Type LINES, a few seconds apart (the time to read); returns what the last one
        printed, a ping run to its end."""
        text = ''
        for line in lines:
            reply = self.session.execute(line)
            text = reply.text
            if reply.job is not None:  # the terminal puts a newline after a first part
                assert self.lab.run_while(lambda: not reply.job.done), 'command did not finish'
                text += ('\n' if text else '') + reply.job.take()
            self.lab.run(3)
        return text


FIRST_TK = []  # the first Tk interpreter of this process


def tk_root():
    """A hidden Tk root for the workbench's tests; they are skipped without a screen.

    On macOS, Tk keeps a pointer to the first interpreter as long as the process lives, and
    its menus read it at any time (tkMacOSXInit.c, _eventInterp): once freed, it crashes.
    The workbench has a single one; the tests make many, and keep the first."""
    import tkinter
    try:
        root = tkinter.Tk()
    except tkinter.TclError as error:
        raise unittest.SkipTest(f'no screen for Tk: {error}') from None
    if not FIRST_TK:
        FIRST_TK.append(root.tk)
    root.withdraw()
    return root


class FakeInternet(Prober):
    """The real Internet as the tests see it, for an Internet node: to each destination, the
    routers on the way and their (address, round-trip time, TTL of their answer); None
    where a router does not answer. The destination answers echo requests, and UDP probes
    (when this computer sends them: UDP) with a port unreachable."""

    name = 'faux Internet'
    PATHS = {'8.8.8.8': [('192.168.0.1', 0.002, 64), ('10.10.0.1', 0.008, 253),
                         ('72.14.215.85', 0.011, 61), ('8.8.8.8', 0.012, 117)]}

    def __init__(self, paths: dict | None = None, delay: float = 0.0, udp: bool = True,
                 gate: threading.Event | None = None) -> None:
        self.paths = self.PATHS if paths is None else paths
        self.delay = delay  # real seconds each probe takes to come back
        self.gate = gate  # when given, each probe comes back only once the test opens it
        self.udp_probes = udp
        self.sent: list[tuple] = []  # (kind, destination, TTL, size)

    def missing(self):
        return None

    def echo(self, dst, ttl, size, timeout):
        self.sent.append(('echo', str(dst), ttl, size))
        return self._walk(dst, ttl, REPLY, 0)

    def udp(self, dst, port, ttl, size, timeout):
        if not self.udp_probes:
            raise Unsupported(self.name)
        self.sent.append(('udp', str(dst), ttl, size))
        return self._walk(dst, ttl, UNREACHABLE, 3)

    def _walk(self, dst, ttl, final, code):
        if self.gate is not None:
            self.gate.wait(10)
        time.sleep(self.delay)
        path = self.paths.get(str(dst))
        if not path or path[min(ttl, len(path)) - 1] is None:
            return Answer(TIMEOUT)
        source, rtt, back = path[min(ttl, len(path)) - 1]
        kind = EXCEEDED if ttl < len(path) else final
        return Answer(kind, ip(source), rtt, back, 0 if kind == EXCEEDED else code)


def closed_port() -> int:
    """A UDP port of 127.0.0.1 where nothing listens: the kernel answers port unreachable."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def provider(lab: Lab, fake=None, threads: bool = False, redirect: dict | None = None):
    """PC1 - SW1 - R1 - Internet: R1's LAN is 192.168.1.0/24, its g0/1 203.0.113.2/24 and its
    default route the Internet node, 203.0.113.1, whose real Internet is FAKE. REDIRECT: where
    real UDP datagrams go instead (the tests' own servers on this computer)."""
    pc(lab, 'PC1', '192.168.1.10/24', '192.168.1.1')
    lab.add('cisco-2960', 'SW1')
    router = lab.add('cisco-2911', 'R1')
    node = lab.add('internet', 'Internet')
    node.world = World(FakeInternet() if fake is None else fake, threads=threads,
                       redirect=redirect)
    cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
    cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
    cable(lab, 'R1', 'GigabitEthernet0/1', 'Internet', 'Ethernet')
    router_port(router, 'GigabitEthernet0/0', '192.168.1.1/24')
    router_port(router, 'GigabitEthernet0/1', '203.0.113.2/24')
    return node
