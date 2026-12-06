"""traceroute / tracert: BusyBox probes parsed, three per hop, printed as IOS, Huawei, Junos, EOS, PAN-OS, FortiOS,
MikroTik, BusyBox and a Windows PC print them; the stopped lab's trace from the network model."""
import unittest

from network_labs.appliances import guest_console, trace
from network_labs.appliances.draft_lab import DraftLab
from network_labs.appliances.microvm import router_chain_example
from network_labs.appliances.spec import validate

from tests.test_rip import TYPED, chain

ANSWER = 'traceroute to 10.0.0.9 (10.0.0.9), 2 hops max, 46 byte packets\n 2  10.0.12.2  0.512 ms\n'


def result(*hops):
    """A trace result from hop addresses (None: silent), each probe 0.4 ms."""
    rows = [{'ttl': ttl, 'probes': [{'address': a, 'time_ms': .4 if a else None, 'flag': None}] * 3} for ttl, a in enumerate(hops, 1)]
    return {'destination': '192.168.3.10', 'hops': rows, 'reached': hops[-1] == '192.168.3.10'}


class ProbeTest(unittest.TestCase):
    def test_busybox_lines(self):
        self.assertEqual(trace.probe(0, ANSWER), {'address': '10.0.12.2', 'time_ms': .512, 'flag': None})
        self.assertEqual(trace.probe(0, ' 3  *\n'), {'address': None, 'time_ms': None, 'flag': None})
        self.assertEqual(trace.probe(0, ' 2  10.0.12.2  0.4 ms !H\n')['flag'], '!H')
        self.assertEqual(trace.probe(1, 'traceroute: sendto: Network is unreachable\n')['flag'], '!N')

    def test_three_probes_per_hop_one_when_silent_and_a_stop_after_silent_hops(self):
        sent = []
        path = {1: '192.168.1.1', 2: '10.0.12.2', 3: '192.168.3.10'}

        def send(ttl):
            sent.append(ttl)
            return {'address': path.get(ttl), 'time_ms': 1.0, 'flag': None}
        walked = trace.walk(send, '192.168.3.10')
        self.assertTrue(walked['reached'])
        self.assertEqual(sent, [1, 1, 1, 2, 2, 2, 3, 3, 3])
        sent.clear()
        path = {1: '192.168.1.1'}
        walked = trace.walk(send, '192.168.3.10')
        self.assertEqual((walked['reached'], len(walked['hops'])), (False, 1 + trace.SILENT_STOP))
        self.assertEqual(sent, [1, 1, 1, 2, 3, 4])  # a silent hop costs one probe, not three
        flagged = trace.walk(lambda ttl: {'address': '192.168.1.1', 'time_ms': 1.0, 'flag': '!N'}, '192.168.3.10')
        self.assertEqual((flagged['reached'], len(flagged['hops'])), (False, 1))

    def test_the_guest_request_is_typed_and_bounded(self):
        from network_labs.appliances.guest_control import request
        for ttl in (0, 31, '3', None):
            with self.assertRaisesRegex(ValueError, 'TTL 1..30'):
                request('/nonexistent', 'trace', destination='10.0.0.9', ttl=ttl)
        with self.assertRaisesRegex(ValueError, 'Only trace accepts a TTL'):
            request('/nonexistent', 'ping', destination='10.0.0.9', ttl=2)

    def test_commands_of_each_dialect(self):
        self.assertEqual(trace.parse('ios', 'tr 10.0.0.9'), (True, '10.0.0.9'))
        self.assertEqual(trace.parse('ios', 'traceroute ip 10.0.0.9'), (True, '10.0.0.9'))
        self.assertEqual(trace.parse('ios', 'traceroute serveur'), (True, None))
        self.assertEqual(trace.parse('ios', 'terminal length 0'), (False, None))
        self.assertEqual(trace.parse('vrp', 'tracert 10.0.0.9'), (True, '10.0.0.9'))
        self.assertEqual(trace.parse('host', 'tracert 10.0.0.9'), (True, '10.0.0.9'))
        self.assertEqual(trace.parse('host', 'traceroute -n 10.0.0.9'), (True, '10.0.0.9'))
        self.assertEqual(trace.parse('junos', 'traceroute 10.0.0.9 no-resolve'), (True, '10.0.0.9'))
        self.assertEqual(trace.parse('junos', 'traceroute no-resolve 10.0.0.9'), (True, '10.0.0.9'))
        self.assertEqual(trace.parse('panos', 'traceroute host 10.0.0.9'), (True, '10.0.0.9'))
        self.assertEqual(trace.parse('panos', 'traceroute 10.0.0.9'), (False, None))  # PAN-OS wants « host »
        self.assertEqual(trace.parse('fortios', 'execute traceroute 10.0.0.9'), (True, '10.0.0.9'))
        self.assertEqual(trace.parse('routeros', '/tool traceroute address=10.0.0.9'), (True, '10.0.0.9'))
        self.assertEqual(trace.unknown('junos', 'traceroute serveur no-resolve'), 'traceroute: unknown host serveur')
        self.assertEqual(trace.unknown('fortios', 'execute traceroute serveur'), 'traceroute: unknown host serveur')


class TextTest(unittest.TestCase):
    def test_ios(self):
        self.assertEqual(trace.ios_text(result('10.0.12.2', None, '192.168.3.10')),
                         'Type escape sequence to abort.\nTracing the route to 192.168.3.10\nVRF info: (vrf in name/id, vrf out name/id)\n'
                         '  1 10.0.12.2 0 msec 0 msec 0 msec\n  2  *  *  *\n  3 192.168.3.10 0 msec 0 msec 0 msec')

    def test_windows_pc(self):
        self.assertEqual(trace.windows_text(result('192.168.1.1', None, '192.168.3.10')),
                         '\nTracing route to 192.168.3.10 over a maximum of 15 hops:\n\n'
                         '  1    <1 ms    <1 ms    <1 ms  192.168.1.1\n'
                         '  2     *        *        *     Request timed out.\n'
                         '  3    <1 ms    <1 ms    <1 ms  192.168.3.10\n\nTrace complete.')

    def test_junos_eos_pan_os_and_fortios_print_freebsd_and_linux_traceroute(self):
        walked = result('10.0.12.2', None, '192.168.3.10')
        self.assertEqual(trace.text('junos', walked, 'traceroute 192.168.3.10').splitlines(),
                         ['traceroute to 192.168.3.10 (192.168.3.10), 15 hops max, 40 byte packets',
                          ' 1  10.0.12.2 (10.0.12.2)  0.400 ms  0.400 ms  0.400 ms', ' 2  * * *',
                          ' 3  192.168.3.10 (192.168.3.10)  0.400 ms  0.400 ms  0.400 ms'])
        self.assertEqual(trace.text('junos', walked, 'traceroute 192.168.3.10 no-resolve').splitlines()[1],
                         ' 1  10.0.12.2  0.400 ms  0.400 ms  0.400 ms')
        self.assertEqual(trace.text('fortios', walked, 'execute traceroute 192.168.3.10').splitlines()[:2],
                         ['traceroute to 192.168.3.10 (192.168.3.10), 15 hops max, 3 probe packets per hop, 84 byte packets',
                          ' 1  10.0.12.2  0.400 ms  0.400 ms  0.400 ms'])
        for syntax, command in (('panos', 'traceroute host 192.168.3.10'), ('eos', 'traceroute 192.168.3.10')):
            self.assertEqual(trace.text(syntax, walked, command).splitlines()[:2],
                             ['traceroute to 192.168.3.10 (192.168.3.10), 15 hops max, 60 byte packets',
                              ' 1  10.0.12.2 (10.0.12.2)  0.400 ms  0.400 ms  0.400 ms'])
        # Probes of one hop answered by two routers: each is named where it starts; a lost probe is a star, a flag follows its time.
        split = {'destination': '192.168.3.10', 'reached': False, 'hops': [{'ttl': 1, 'probes': [
            {'address': '10.0.12.2', 'time_ms': 1.5, 'flag': None}, {'address': None, 'time_ms': None, 'flag': None},
            {'address': '10.0.13.2', 'time_ms': 2.25, 'flag': '!H'}]}]}
        self.assertEqual(trace.unix_text(split, '15 hops max, 60 byte packets', resolve=False).splitlines()[1],
                         ' 1  10.0.12.2  1.500 ms * 10.0.13.2  2.250 ms !H')

    def test_mikrotik_prints_a_table_of_hops(self):
        self.assertEqual(trace.text('routeros', result('10.0.12.2', None, '192.168.3.10'), '/tool traceroute 192.168.3.10'),
                         ' # ADDRESS                          LOSS SENT    LAST     AVG    BEST   WORST STD-DEV STATUS\n'
                         ' 1 10.0.12.2                          0%    3   0.4ms     0.4     0.4     0.4       0\n'
                         ' 2                                  100%    3 timeout\n'
                         ' 3 192.168.3.10                       0%    3   0.4ms     0.4     0.4     0.4       0')
        mixed = {'destination': '192.168.3.10', 'reached': False, 'hops': [
            {'ttl': 1, 'probes': [{'address': '10.0.12.2', 'time_ms': 1.5, 'flag': None},
                                  {'address': '10.0.12.2', 'time_ms': 11.62, 'flag': None},
                                  {'address': None, 'time_ms': None, 'flag': None}]},
            {'ttl': 2, 'probes': [{'address': '10.0.23.2', 'time_ms': 2.0, 'flag': '!N'}] * 3}]}
        self.assertEqual(trace.routeros_text(mixed).splitlines()[1:],
                         [' 1 10.0.12.2                         33%    3 timeout     6.6     1.5    11.6     5.1',
                          ' 2 10.0.23.2                          0%    3     2ms       2       2       2       0 net unreachable'])

    def test_busybox_and_huawei(self):
        self.assertEqual(trace.busybox_text(result('192.168.1.1', None)).splitlines()[1:],
                         [' 1  192.168.1.1  0.400 ms  0.400 ms  0.400 ms', ' 2  *  *  *'])
        self.assertEqual(trace.vrp_text(result('10.0.12.2')).splitlines()[1], ' 1 10.0.12.2 1 ms  1 ms  1 ms')


class DraftTraceTest(unittest.TestCase):
    def setUp(self):
        self.box = {'spec': chain()}
        self.lab = DraftLab(lambda: self.box['spec'], lambda spec: self.box.update(spec=validate(spec)))

    def type(self, node, *lines):
        console = guest_console.Console('rip-lab', node, lambda name: self.lab)
        return [console.line(line) for line in lines]

    def test_hops_from_the_model_as_routing_is_typed(self):
        silent = self.type('PC1', 'tracert 192.168.3.10')[0]
        self.assertRegex(silent, r'  1 .* ms  192\.168\.1\.1\n')  # R1 answers; nothing knows the way further
        self.assertEqual(silent.count('Request timed out.'), trace.SILENT_STOP)
        for name, lines in TYPED.items():
            self.type(name, *lines)
        found = self.type('PC1', 'tracert 192.168.3.10')[0]
        self.assertRegex(found,
                         r'  1 .* ms  192\.168\.1\.1\n  2 .* ms  10\.0\.12\.2\n  3 .* ms  10\.0\.23\.2\n  4 .* ms  192\.168\.3\.10\n')
        self.assertRegex(self.type('R1', 'en', 'traceroute 192.168.3.10')[-1], r'\n  1 10\.0\.12\.2 1 msec .*\n  2 10\.0\.23\.2 ')
        # An ACL on R2 that drops what comes from PC1's LAN: R2 and everything after it stay silent.
        self.type('R2', 'en', 'conf t', 'access-list 1 deny 192.168.1.0 0.0.0.255', 'access-list 1 permit any', 'int g0/0/0',
                  'ip access-group 1 in', 'end')
        dropped = self.type('PC1', 'traceroute 192.168.3.10')[0].splitlines()
        self.assertEqual(dropped[1:], [' 1  192.168.1.1  1.000 ms  1.000 ms  1.000 ms', ' 2  *  *  *', ' 3  *  *  *', ' 4  *  *  *'])

    def test_a_ping_reply_loses_one_ttl_per_router_on_the_way_as_busybox_shows_it(self):
        self.assertEqual(self.type('PC1', 'ping -c 2 192.168.3.10')[0],  # no route yet: BusyBox prints no line for a lost echo
                         'PING 192.168.3.10 (192.168.3.10): 56 data bytes\n\n--- 192.168.3.10 ping statistics ---\n'
                         '2 packets transmitted, 0 packets received, 100% packet loss')
        for name, lines in TYPED.items():
            self.type(name, *lines)
        for address, ttl in (('192.168.1.1', 64), ('10.0.12.2', 63), ('192.168.3.10', 61)):  # R1 itself, R2 past R1, PC past three
            pinged = self.type('PC1', f'ping -c 2 {address}')[0].splitlines()
            self.assertEqual(pinged[1:3], [f'64 bytes from {address}: seq={n} ttl={ttl} time=1.000 ms' for n in range(2)])
            self.assertEqual(pinged[-1], 'round-trip min/avg/max = 1.000/1.000/1.000 ms')


class VendorTraceTest(unittest.TestCase):
    """Each brand's traceroute from R1 of the router chain (two hops to VM3), answered by the stopped lab."""
    def console(self, model):
        spec = router_chain_example('/k', '/d')
        node = next(n for n in spec['nodes'] if n['name'] == 'R1')
        node['model'] = model
        if model in ('fortigate', 'palo-alto'):
            node.update(role='firewall', firewall={'default': 'accept', 'stateful': True, 'rules': [], 'nat': []})
        box = {'spec': validate(spec)}
        lab = DraftLab(lambda: box['spec'], lambda changed: box.update(spec=validate(changed)))
        return guest_console.Console('chain', 'R1', lambda name: lab)

    def test_each_brand_traces_in_its_own_layout(self):
        resolved = ' 2  198.51.100.20 (198.51.100.20)  1.000 ms  1.000 ms  1.000 ms'
        cases = {'juniper-mx204': ('traceroute 198.51.100.20', resolved),
                 'palo-alto': ('traceroute host 198.51.100.20', resolved),
                 'arista-7280r': ('traceroute 198.51.100.20', resolved),
                 'fortigate': ('execute traceroute 198.51.100.20', ' 2  198.51.100.20  1.000 ms  1.000 ms  1.000 ms'),
                 'mikrotik-ccr': ('/tool traceroute 198.51.100.20',
                                  ' 2 198.51.100.20                      0%    3     1ms       1       1       1       0')}
        for model, (command, last) in cases.items():
            with self.subTest(model=model):
                console = self.console(model)
                traced = console.line(command).splitlines()
                self.assertEqual((len(traced), traced[-1]), (3, last))
                self.assertNotEqual(console.mode, 'config')  # RouterOS: « /tool traceroute » changes nothing
        self.assertEqual(self.console('juniper-mx204').line('traceroute serveur'), 'traceroute: unknown host serveur')
        self.assertEqual(self.console('mikrotik-ccr').line('/tool traceroute serveur'), 'invalid value for argument address')


if __name__ == '__main__':
    unittest.main()
