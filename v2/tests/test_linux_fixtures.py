"""The lab's Ubuntu server against a real one: tools/capture_linux.py's steps, replayed in
a lab like its own, each output compared with the capture (tests/linux_fixtures.py).

The capture's lab: the server (192.168.1.10/24 from netplan, gateway .1, DNS server .53),
a Linux router (forwarding, TTL 255 like IOS) and a far host 10.2.2.10/24. Here the router
is an IOS 2911, the DNS server a PC on the server's switch. Every case of the capture is in
exactly one of: compared, PEER_DIFFERS (the router is not the same) or NOT_SIMULATED.
"""

import importlib.util
import unittest
from pathlib import Path

from helpers import ping
from linux_fixtures import CASES, Bash, expected, lines, masked, server_lab

TOOLS = Path(__file__).resolve().parent.parent / 'tools' / 'linux_cases.py'
SPEC = importlib.util.spec_from_file_location('linux_cases', TOOLS)
STEPS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(STEPS)
PASSWORD = 'ubuntu'

PEER_DIFFERS = {
    'ping_no_net': 'which ICMP message IOS sends for a network it has no route to is not '
                   'verified (the capture: a Linux router, Net Unreachable)',
    'tracepath_no_net': 'the same, and IOS answers TTL 1 with "time exceeded" first',
    'ping_lost': 'the capture\'s router dropped 10.7.0.0/16 without a word (a blackhole '
                 'route); the IOS router answers',
    'tracepath_lost': 'the same blackhole route',
}
NOT_SIMULATED = {
    'addr_wildcard': 'the lab keeps one IPv4 address per card: a second one is refused',
    'cnf_pnig': "command-not-found's database (every command of Ubuntu's archive) is not in "
                'the lab: it says so for a word one letter from a command',
    'cnf_tracpath': 'the same',
}
AS_SET = {'ip_neigh_failed', 'ip_n_dev'}  # the kernel lists neighbours in its hash's order
CNF = ('traceroute', 'ifconfig', 'netstat', 'route', 'arp', 'tracert', 'ipconfig', 'xyzzy')
SUDO = {
    'sudo_wrong': ('sudo -k; sudo ip link set enp1s0 up', ['wrong1', 'wrong2', 'wrong3']),
    'sudo_right': ('sudo -k; sudo ip -br link show enp1s0; sudo ip -br link show lo',
                   ['wrong1', PASSWORD]),
    'sudo_usage': ('sudo', []),
    'sudo_not_found': ('sudo -k; sudo nosuchcmd', [PASSWORD]),
    'sudo_ctrl_c': ('sudo -k; sudo true', ['\x03']),
}


class Replay(unittest.TestCase):
    seen: dict[str, str]
    macs: dict[str, str]
    lease: str | None = None

    def check(self, names) -> None:
        for name in names:
            if name in PEER_DIFFERS or name in NOT_SIMULATED:
                continue
            with self.subTest(case=name):
                want = masked(expected(name, self.macs, self.lease))
                got = masked(self.seen[name])
                if name in AS_SET or name.startswith('cnf_'):
                    self.assertEqual(lines(got), lines(want))
                else:
                    self.assertEqual(got, want)


class FixedAddressTest(Replay):
    """The capture's first lab, step by step: as root, as the user, the card down and up,
    the cable's far end gone, an address typed by hand, commands not installed, sudo."""

    @classmethod
    def setUpClass(cls):
        lab, server, cls.macs = server_lab()
        cls.lab, seen = lab, {}
        cls.seen = seen
        user = Bash(lab, 'vm')
        seen['bash_hint'] = user.greeting
        root = Bash(lab, 'vm', user.system)
        root.root(PASSWORD)
        # IOS drops the packet that starts an ARP request, where Linux keeps it: the router
        # learns the far host first, as the capture's had nothing to learn by then
        ping(lab, lab.devices['R1'], '10.2.2.10', count=1)
        for name, command in STEPS.STATIC + STEPS.MORE + STEPS.ERRORS:
            output = root.run(command)
            if name is not None:
                seen[name] = output
        for name, command in STEPS.AS_USER:
            seen[name] = user.run(command)
        cls.link_changes(root)
        cls.by_hand(root)
        for word in CNF:
            seen[f'cnf_{word}'] = user.run(word)
        for word in ('ifconfig', 'tracert'):
            seen[f'cnf_root_{word}'] = root.run(word)
        for name, (command, answers) in SUDO.items():
            seen[name] = user.typed(command, answers)

    @classmethod
    def unplug(cls, link, root, *names) -> None:
        """The cable's far end down for 2 s, then up again for 3 s."""
        ends = link.a, link.b
        cls.lab.unplug(link)
        cls.lab.run(2)
        for name in names:
            cls.seen[name] = root.run(STEPS_BY_NAME.get(name, 'ip a'))
        cls.lab.plug(*ends)
        cls.lab.run(3)

    @classmethod
    def link(cls):
        card = cls.lab.port('vm', 'enp1s0')
        return next(each for each in cls.lab.links if card in (each.a, each.b))

    @classmethod
    def link_changes(cls, root) -> None:
        """The card down by hand, then up again; then the cable's far end gone."""
        seen = cls.seen
        root.run('ip link set enp1s0 down')
        for name, command in (('ip_a_down', 'ip a'), ('ip_r_down', 'ip r'),
                              ('ping_down', 'ping -c 1 10.2.2.10'),
                              ('tracepath_down', 'tracepath -n 10.2.2.10'),
                              ('route_get_down', 'ip route get 10.2.2.10')):
            seen[name] = root.run(command)
        root.run('ip link set enp1s0 up; sleep 3')
        seen['ip_r_up_again'] = root.run('ip r')
        cls.unplug(cls.link(), root, 'ip_a_no_carrier', 'ip_r_no_carrier')
        seen['ip_r_carrier_back'] = root.run('ip r')

    @classmethod
    def by_hand(cls, root) -> None:
        """The address and the default route typed with `ip` on an emptied card."""
        seen = cls.seen
        root.run('ip addr flush dev enp1s0')
        seen['ip_a_flushed'], seen['ip_r_flushed'] = root.run('ip a'), root.run('ip r')
        root.run('ip addr add 192.168.1.10/24 dev enp1s0')
        seen['ip_a_manual'], seen['ip_r_manual'] = root.run('ip a'), root.run('ip r')
        root.run('ip route add default via 192.168.1.1')
        seen['ip_r_manual_default'] = root.run('ip r')
        root.run('ip link set enp1s0 down; ip link set enp1s0 up; sleep 3')
        seen['manual_ip_a_up_again'] = root.run('ip a')
        seen['manual_ip_r_up_again'] = root.run('ip r')
        root.run('ip addr add 192.168.1.10/24 dev enp1s0')
        root.run('ip route add default via 192.168.1.1')
        cls.unplug(cls.link(), root, 'manual_ip_a_no_carrier', 'manual_ip_r_no_carrier',
                   'manual_ping_no_carrier')
        seen['manual_ip_a_carrier_back'] = root.run('ip a')
        seen['manual_ip_r_carrier_back'] = root.run('ip r')

    def test_each_case(self):
        self.check(self.seen)


STEPS_BY_NAME = {
    'ip_a_no_carrier': 'ip a', 'ip_r_no_carrier': 'ip r',
    'manual_ip_a_no_carrier': 'ip a', 'manual_ip_r_no_carrier': 'ip r',
    'manual_ping_no_carrier': 'ping -c 1 -W 1 10.2.2.10',
}


class NoDnsTest(Replay):
    """netplan without a DNS server: names fail at once."""

    @classmethod
    def setUpClass(cls):
        lab, _, cls.macs = server_lab(dns=None)
        root = Bash(lab, 'vm')
        root.root(PASSWORD)
        cls.seen = {'nodns_ping_name': root.run('ping -c 1 pc2.lab.test'),
                    'nodns_tracepath': root.run('tracepath 10.2.2.10')}

    def test_each_case(self):
        self.check(self.seen)


class DhcpTest(Replay):
    """The installer's DHCP on the card, from the router: its routes, its DNS server's."""

    def lab_with(self, dns: str):
        lab, server, self.macs = server_lab(dhcp=dns)
        self.lease = str(server.addresses[0].interface.ip)
        return Bash(lab, 'vm')

    def test_dns_server_on_the_router(self):
        user = self.lab_with('192.168.1.1')
        self.seen = {'dhcp_ip_a': user.run('ip a'), 'dhcp_ip_r': user.run('ip r')}
        self.check(self.seen)

    def test_dns_server_beyond_it(self):
        user = self.lab_with('8.8.8.8')
        self.seen = {'dhcp_far_dns_ip_r': user.run('ip r')}
        self.check(self.seen)


class AccountTest(unittest.TestCase):
    def test_every_case_is_in_one_list(self):
        compared = {name for name, _ in STEPS.STATIC + STEPS.MORE + STEPS.ERRORS + STEPS.AS_USER
                    if name is not None}
        compared |= {'bash_hint', 'ip_r_carrier_back', 'ip_a_down', 'ip_r_down', 'ping_down',
                     'tracepath_down', 'route_get_down', 'ip_r_up_again', 'ip_a_flushed',
                     'ip_r_flushed', 'ip_a_manual', 'ip_r_manual', 'ip_r_manual_default',
                     'manual_ip_a_up_again', 'manual_ip_r_up_again',
                     'manual_ip_a_carrier_back', 'manual_ip_r_carrier_back',
                     'nodns_ping_name', 'nodns_tracepath', 'dhcp_ip_a', 'dhcp_ip_r',
                     'dhcp_far_dns_ip_r', 'cnf_root_ifconfig', 'cnf_root_tracert'}
        compared |= set(STEPS_BY_NAME) | set(SUDO) | {f'cnf_{word}' for word in CNF}
        self.assertFalse(set(PEER_DIFFERS) & set(NOT_SIMULATED))
        compared -= set(PEER_DIFFERS) | set(NOT_SIMULATED)
        self.assertEqual(compared | set(PEER_DIFFERS) | set(NOT_SIMULATED), set(CASES))


if __name__ == '__main__':
    unittest.main()
