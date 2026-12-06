"""A stopped lab's ARP tables: each ping and traceroute typed in its terminals leaves on its way the entries the running
lab's kernels would (the sender resolves its next hop; the next hop, asked, keeps the sender), each with the MAC that
answers for the address now. Done on the HSRP lab (tests/test_hsrp.py): PC1 → virtual 192.168.1.1 (R1 active) → SRV,
the reply SRV → virtual 10.0.0.1 (R2 active) → PC1."""
import unittest

from network_labs.appliances import guest_console, runtime, web_management
from network_labs.appliances.draft_lab import DraftLab
from network_labs.appliances.microvm import router_chain_example
from network_labs.appliances.spec import validate
from network_labs.appliances.ui_quick import QuickEditing
from tests.test_hsrp import configured


def mac(name, port):
    return runtime.guest_mac(name, port)


def cisco(address):
    digits = address.replace(':', '')
    return f'{digits[:4]}.{digits[4:8]}.{digits[8:]}'


class Window:
    """What a stopped lab's terminals use of the workbench: each tab makes its own DraftLab (QuickEditing.draft_cli), a
    PC's page its own too (web_management._host_line)."""
    draft_cli = QuickEditing.draft_cli
    view_lab, states = None, {}

    def __init__(self, box):
        self.box = box

    def editing_spec(self):
        return self.box['spec']

    def draft_commit(self, spec):
        self.box['spec'] = validate(spec)

    def typed(self, name, text):
        server = self.draft_cli()  # a new terminal tab
        server.answer({'op': 'open', 'session': 'terminal1', 'node': name})
        return server.answer({'op': 'line', 'session': 'terminal1', 'node': name, 'text': text})['reply']


class LearningTest(unittest.TestCase):
    def setUp(self):
        self.box = configured()
        self.lab = DraftLab(lambda: self.box['spec'], lambda spec: self.box.update(spec=validate(spec)))

    def type(self, name, *lines):
        console = guest_console.Console('hsrp', name, lambda _: self.lab)
        return [console.line(line) for line in lines]

    def node(self, name):
        return next(n for n in self.box['spec']['nodes'] if n['name'] == name)

    def test_a_ping_leaves_on_each_link_what_the_running_lab_would(self):
        self.assertEqual(self.type('PC1', 'ip neigh', 'arp -a'), ['', 'No ARP Entries Found.'])  # nothing sent yet
        self.assertIn('2 packets received', self.type('PC1', 'ping -c 2 10.0.0.10')[0])
        # PC1 resolved its gateway: the HSRP group's MAC (group 1, version 1); R2, sending the reply onto the LAN, asked
        # for PC1, which kept R2's own address.
        self.assertEqual(self.type('PC1', 'ip neigh')[0], '192.168.1.1 dev eth0 lladdr 00:00:0c:07:ac:01 REACHABLE\n'
                                                          f'192.168.1.3 dev eth0 lladdr {mac("R2", "eth0")} REACHABLE')
        self.assertEqual(self.type('SRV', 'ip neigh')[0], '10.0.0.1 dev eth0 lladdr 00:00:0c:9f:f0:02 REACHABLE\n'
                                                          f'10.0.0.2 dev eth0 lladdr {mac("R1", "eth1")} REACHABLE')
        shown = self.type('R1', 'en', 'show arp')[1].splitlines()
        self.assertEqual(shown[1:], [f'Internet  10.0.0.2                -   {cisco(mac("R1", "eth1"))}  ARPA   GigabitEthernet0/0/1',
                                     f'Internet  10.0.0.10               0   {cisco(mac("SRV", "eth0"))}  ARPA   GigabitEthernet0/0/1',
                                     f'Internet  192.168.1.2             -   {cisco(mac("R1", "eth0"))}  ARPA   GigabitEthernet0/0/0',
                                     f'Internet  192.168.1.10            0   {cisco(mac("PC1", "eth0"))}  ARPA   GigabitEthernet0/0/0'])
        self.assertIn('192.168.1.1           00-00-0C-07-AC-01     dynamic', self.type('PC1', 'arp -a')[0])

    def test_a_failed_ping_or_a_traceroute_learns_as_far_as_it_went(self):
        self.type('PC1', 'ping -c 1 172.16.0.1')  # R1 has no route: the echo stops there
        self.assertEqual(self.lab.learned, {'PC1': {('eth0', '192.168.1.1')}, 'R1': {('eth0', '192.168.1.10')}})
        self.assertIn(' 2  192.168.1.10 ', self.type('SRV', 'traceroute 192.168.1.10')[0])
        self.assertEqual(self.lab.learned['SRV'], {('eth0', '10.0.0.1'), ('eth0', '10.0.0.2')})

    def test_an_entry_answers_with_who_holds_the_address_now(self):
        self.type('PC1', 'ping -c 1 10.0.0.10')
        self.type('R1', 'en', 'conf t', 'int g0/0/0', 'shutdown', 'end')
        # R2 takes the virtual address over with the same MAC; R1's port, down, has forgotten its neighbours (Linux flushes).
        self.assertIn('192.168.1.1 dev eth0 lladdr 00:00:0c:07:ac:01 REACHABLE', self.type('PC1', 'ip neigh')[0])
        self.assertEqual(self.lab.query_node('R1', 'neighbors'), f'10.0.0.10 dev eth1 lladdr {mac("SRV", "eth0")} REACHABLE\n')
        self.node('SRV')['interfaces']['eth0'] = '10.0.0.20/24'  # renumbered: nothing answers for 10.0.0.10 any more
        self.box['spec'] = validate(self.box['spec'])
        self.assertNotIn('10.0.0.10', self.lab.query_node('R2', 'neighbors'))
        self.assertIn('192.168.1.10 dev eth0', self.lab.query_node('R2', 'neighbors'))

    def test_the_terminals_and_pages_of_a_window_share_their_tables(self):
        window = Window(self.box)
        self.assertIn('1 packets received', window.typed('PC1', 'ping -c 1 10.0.0.10'))
        self.assertIn('10.0.0.1 dev eth0 lladdr 00:00:0c:9f:f0:02', window.typed('SRV', 'ip neigh'))
        srv = self.node('SRV')
        self.assertIn('10.0.0.2 dev eth0', web_management._host_line(window, self.box['spec'], srv, 'ip neigh'))
        self.assertEqual(Window(self.box).typed('SRV', 'ip neigh'), '')  # another window has sent nothing


class VendorTableTest(unittest.TestCase):
    def test_a_huawei_router_on_the_way_lists_both_neighbours_as_dynamic(self):
        spec = router_chain_example('/k', '/d')
        next(n for n in spec['nodes'] if n['name'] == 'R1')['model'] = 'huawei-ar6120'
        box = {'spec': validate(spec)}
        lab = DraftLab(lambda: box['spec'], lambda changed: box.update(spec=validate(changed)))
        guest_console.Console('chain', 'VM2', lambda _: lab).line('ping -c 1 198.51.100.20')
        shown = guest_console.Console('chain', 'R1', lambda _: lab).line('dis arp').splitlines()
        vrp = {name: '-'.join(mac(name, port).replace(':', '')[i:i + 4] for i in (0, 4, 8)) for name, port in
               (('VM2', 'eth0'), ('R2', 'eth0'))}
        self.assertEqual([shown[4], shown[6], shown[-1]],
                         [f'192.0.2.20      {vrp["VM2"]}  20        D-0         GE0/0/0',
                          f'203.0.113.2     {vrp["R2"]}  20        D-0         GE0/0/1',
                          'Total:4         Dynamic:2       Static:0     Interface:2'])


if __name__ == '__main__':
    unittest.main()
