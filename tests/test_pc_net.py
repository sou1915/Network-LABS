"""A PC's real network commands (pc_net): netstat from the guest's socket tables and counters, route print / route -n,
pathping from a real trace and echoes, netsh shown and changed, ipconfig /renew, tracert to a name. The tables are what
a guest kernel writes; the terminal is a stand-in for a running micro-VM PC."""
import copy
import unittest

from network_labs.appliances import pc_net

TCP = '''  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 00000000:0050 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 1234 1 0000000000000000 100 0 0 10 0
   1: 6400FA0A:C350 22D8B85D:0050 01 00000000:00000000 00:00000000 00000000     0        0 1235 1 0000000000000000 20 4 30 10 -1
   2: 6400FA0A:C351 22D8B85D:01BB 06 00000000:00000000 03:00001773 00000000     0        0 0 3 0000000000000000
'''
UDP = '''   sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode ref pointer drops
  11: 00000000:0044 00000000:0000 07 00000000:00000000 00:00000000 00000000     0        0 1236 2 0000000000000000 0
'''
DEV = '''Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo:     100       2    0    0    0     0          0         0      100       2    0    0    0     0       0          0
  eth0:  123456     300    1    2    0     0          0        10    65432     250    0    0    0     0       0          0
'''
SNMP = ('Ip: Forwarding DefaultTTL InReceives InHdrErrors InAddrErrors ForwDatagrams InUnknownProtos InDiscards InDelivers '
        'OutRequests OutDiscards OutNoRoutes\n') + '''Ip: 2 64 500 0 0 0 0 0 480 470 0 0
Icmp: InMsgs InErrors InCsumErrors InDestUnreachs InTimeExcds InParmProbs InSrcQuenchs InRedirects InEchos InEchoReps
Icmp: 12 0 0 1 3 0 0 0 0 8
Tcp: RtoAlgorithm RtoMin RtoMax MaxConn ActiveOpens PassiveOpens AttemptFails EstabResets CurrEstab InSegs OutSegs RetransSegs
Tcp: 1 200 120000 -1 4 0 1 0 1 90 85 2
Udp: InDatagrams NoPorts InErrors OutDatagrams
Udp: 30 1 0 29
'''
ADDRESSES = '''1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue qlen 1000
    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00
    inet 127.0.0.1/8 scope host lo
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc pfifo_fast qlen 1000
    link/ether 02:00:0a:fa:00:64 brd ff:ff:ff:ff:ff:ff
    inet 10.250.0.100/24 brd 10.250.0.255 scope global eth0
'''
ROUTES = 'default via 10.250.0.1 dev eth0 \n10.250.0.0/24 dev eth0 scope link  src 10.250.0.100 \n'


class TablesTest(unittest.TestCase):
    def test_sockets_decode_the_kernel_byte_order(self):
        found = pc_net.sockets(TCP, UDP)
        self.assertIn(('tcp', ('0.0.0.0', 80), ('0.0.0.0', 0), 'LISTEN'), found)
        self.assertIn(('tcp', ('10.250.0.100', 50000), ('93.184.216.34', 80), 'ESTABLISHED'), found)
        self.assertIn(('udp', ('0.0.0.0', 68), ('0.0.0.0', 0), ''), found)

    def test_netstat_as_windows_and_linux_print_it(self):
        found = pc_net.sockets(TCP, UDP)
        plain = pc_net.netstat_windows(found, everything=False)
        self.assertIn('Connexions actives', plain)
        self.assertIn('  TCP    10.250.0.100:50000     93.184.216.34:80       ESTABLISHED', plain)
        self.assertIn('TIME_WAIT', plain)
        self.assertNotIn('LISTENING', plain)  # without -a: connections only
        everything = pc_net.netstat_windows(found, everything=True, owners=True)
        self.assertIn('  TCP    0.0.0.0:80             0.0.0.0:0              LISTENING       -', everything)
        self.assertIn('  UDP    0.0.0.0:68             *:*', everything)
        listening = pc_net.netstat_linux(found, {'t', 'u', 'l', 'n'})
        self.assertIn('Active Internet connections (only servers)', listening)
        self.assertRegex(listening, r'tcp\s+0\s+0 0\.0\.0\.0:80\s+0\.0\.0\.0:\*\s+LISTEN')
        self.assertNotIn('ESTABLISHED', listening)
        self.assertIn('93.184.216.34:80', pc_net.netstat_linux(found, {'a', 'n'}))

    def test_options_are_checked(self):
        self.assertEqual(pc_net.flags(['-ano'], 'anoers'), {'a', 'n', 'o'})
        self.assertEqual(pc_net.flags(['-a', '/n'], 'anoers'), {'a', 'n'})
        with self.assertRaisesRegex(ValueError, '-b non prise en charge'):
            pc_net.flags(['-b'], 'anoers')

    def test_route_print_and_route_n(self):
        printed = pc_net.route_print(ADDRESSES, ROUTES)
        self.assertIn('  2...02 00 0a fa 00 64 ......Ethernet', printed)
        self.assertRegex(printed, r'\n\s+0\.0\.0\.0\s+0\.0\.0\.0\s+10\.250\.0\.1\s+10\.250\.0\.100\s+25\n')
        self.assertRegex(printed, r'\n\s+10\.250\.0\.0\s+255\.255\.255\.0\s+On-link\s+10\.250\.0\.100\s+281\n')
        self.assertIn('Itinéraires persistants :', printed)
        linux = pc_net.route_linux(ROUTES)
        self.assertIn('0.0.0.0         10.250.0.1      0.0.0.0         UG    0      0        0 eth0', linux)
        self.assertIn('10.250.0.0      0.0.0.0         255.255.255.0   U     0      0        0 eth0', linux)

    def test_counters_and_protocol_statistics(self):
        windows = pc_net.interface_statistics(DEV, windows=True)
        self.assertRegex(windows, r'Octets\s+123456\s+65432')  # the loopback is not counted, as on Windows
        self.assertRegex(windows, r'Paquets unicast\s+290\s+250')
        self.assertIn('eth0', pc_net.interface_statistics(DEV, windows=False))
        statistics = pc_net.protocol_statistics(SNMP)
        self.assertRegex(statistics, r'Paquets reçus\s+= 500')
        self.assertRegex(statistics, r'Réponses écho reçues\s+= 8')
        self.assertRegex(statistics, r'Segments retransmis\s+= 2')

    def test_pathping_counts_loss_where_it_happens(self):
        probes = {'10.250.0.1': [(True, 1.0)] * 10, '8.8.8.8': [(True, 12.0)] * 9 + [(False, None)]}
        text = pc_net.pathping('dns.google [8.8.8.8]', 'PC1 [10.250.0.100]', ['10.250.0.1', None, '8.8.8.8'], probes)
        self.assertIn('Détermination de l’itinéraire vers dns.google [8.8.8.8]', text)
        self.assertIn('  0  PC1 [10.250.0.100]', text)
        self.assertRegex(text, r'\n\s+1\s+1ms\s+0/  10 =  0%\s+0/  10 =  0%\s+10\.250\.0\.1')
        self.assertRegex(text, r'\n\s+3\s+12ms\s+1/  10 = 10%\s+0/  10 =  0%\s+8\.8\.8\.8')
        self.assertIn('Itinéraire déterminé.', text)

    def test_netsh_names_and_values(self):
        self.assertEqual((pc_net.port_of('Ethernet'), pc_net.port_of('Ethernet 2'), pc_net.port_of('Wi-Fi')), ('eth0', 'eth1', None))
        self.assertEqual(pc_net.netsh_values(['Ethernet', 'static', '10.0.0.5', '255.255.255.0', 'gateway=10.0.0.1'],
                                             ['name', 'source', 'address', 'mask', 'gateway']),
                         {'name': 'Ethernet', 'source': 'static', 'address': '10.0.0.5', 'mask': '255.255.255.0', 'gateway': '10.0.0.1'})


class RunningPC:
    """A stand-in for a running micro-VM PC's terminal: its agent's tables, a trace, echoes, its project node."""
    name = 'PC1'

    def __init__(self, model='windows-11'):
        self.spec = {'nodes': [{'name': 'PC1', 'role': 'host', 'model': model, 'interfaces': {'eth0': ''},
                                'dhcp_clients': ['eth0']}], 'links': [],
                     'external': [{'name': 'Internet', 'node': 'PC1', 'port': 'eth0', 'mode': 'nat', 'address': '10.250.0.1/24'}]}
        self.asked, self.addresses = [], ADDRESSES

    def node(self, spec=None):
        return (spec or self.spec)['nodes'][0]

    def spec_now(self):
        return self.spec

    def query(self, operation):
        return {'addresses': self.addresses, 'routes': ROUTES}[operation]

    def guest(self, operation, **values):
        self.asked.append((operation, values))
        return {'procnet-tcp': TCP, 'procnet-udp': UDP, 'procnet-dev': DEV, 'procnet-snmp': SNMP}.get(operation, '')

    def service(self, operation, values):
        assert operation == 'resolve' and values[0] == '10.250.0.1', (operation, values)  # the exit is the DNS server
        return (0, 'A 8.8.8.8\n') if values[1] == 'dns.google' else (1, 'NXDOMAIN')

    def trace(self, destination):
        probe = lambda address, ms: {'address': address, 'time_ms': ms, 'flag': None}
        return {'destination': destination, 'reached': True,
                'hops': [{'ttl': 1, 'probes': [probe('10.250.0.1', .5)] * 3}, {'ttl': 2, 'probes': [probe(destination, 11.)] * 3}]}

    def ping(self, destination, count=5):
        return {'replies': [{'ok': True, 'ttl': 117, 'time_ms': 11.0}] * count}

    def node_change(self, mutate):
        wanted = copy.deepcopy(self.node())
        mutate(wanted)
        self.spec['nodes'][0] = wanted
        return 'Appliqué au nœud en marche (relu dans la micro-VM).'


class TerminalTest(unittest.TestCase):
    def test_a_windows_pc_on_the_internet_exit(self):
        pc = RunningPC()
        self.assertIn('LISTENING', pc_net.command(pc, 'netstat -ano', windows=True))
        self.assertIn('IPv4 Table de routage', pc_net.command(pc, 'route print', windows=True))
        self.assertIn('IPv4 Table de routage', pc_net.command(pc, 'netstat -r', windows=True))
        self.assertIn('Statistiques de l’interface', pc_net.command(pc, 'netstat -e', windows=True))
        traced = pc_net.command(pc, 'tracert dns.google', windows=True)
        self.assertIn('Détermination de l’itinéraire vers dns.google [8.8.8.8]', traced)
        self.assertIn('Impossible de résoudre le nom système cible nowhere.invalid', pc_net.command(pc, 'tracert nowhere.invalid', True))
        path = pc_net.command(pc, 'pathping -q 4 dns.google', windows=True)
        self.assertRegex(path, r'\n\s+2\s+11ms\s+0/   4 =  0%\s+0/   4 =  0%\s+8\.8\.8\.8')
        config = pc_net.command(pc, 'netsh interface ipv4 show config', windows=True)
        self.assertRegex(config, r'DHCP activé :\s+Oui\n')
        self.assertRegex(config, r'Serveurs DNS configurés via DHCP :\s+10\.250\.0\.1\n')  # the exit, as a home router
        self.assertIn('Connecté', pc_net.command(pc, 'netsh interface show interface', windows=True))

    def test_netsh_changes_the_running_pc(self):
        pc = RunningPC()
        self.assertEqual(pc_net.command(pc, 'netsh interface ipv4 set address name="Ethernet" source=static address=10.250.0.50 '
                                            'mask=255.255.255.0 gateway=10.250.0.1', windows=True), 'Ok.')
        node = pc.node()
        self.assertEqual((node['interfaces']['eth0'], node['dhcp_clients'], node['gateway']), ('10.250.0.50/24', [], '10.250.0.1'))
        self.assertEqual(pc_net.command(pc, 'netsh interface ipv4 set dnsservers "Ethernet" static 1.1.1.1', windows=True), 'Ok.')
        self.assertEqual(pc.node()['resolvers'], ['1.1.1.1'])
        self.assertRegex(pc_net.command(pc, 'netsh interface ipv4 show dnsservers', windows=True),
                         r'Serveurs DNS configurés statiquement :\s+1\.1\.1\.1\n')
        self.assertEqual(pc_net.command(pc, 'netsh interface ipv4 set address name="Ethernet" source=dhcp', windows=True), 'Ok.')
        self.assertEqual((pc.node()['interfaces']['eth0'], pc.node()['dhcp_clients']), ('', ['eth0']))
        self.assertNotIn('gateway', pc.node())  # it went with the static address
        self.assertIn('n’est pas valide', pc_net.command(pc, 'netsh interface ipv4 set address name="Wi-Fi" source=dhcp', True))
        self.assertIn('Commandes netsh prises en charge', pc_net.command(pc, 'netsh wlan show profiles', windows=True))

    def test_ipconfig_renew_asks_the_guest_and_waits_for_the_lease(self):
        pc = RunningPC()
        self.assertIn('10.250.0.100', pc_net.command(pc, 'ipconfig /renew', windows=True))
        self.assertEqual(pc.asked, [('dhcp-renew', {'interface': 'eth0'})])
        pc.node()['dhcp_clients'] = []
        self.assertIn('Aucun adaptateur', pc_net.command(pc, 'ipconfig /release', windows=True))

    def test_a_linux_pc(self):
        pc = RunningPC(model='linux-ubuntu')
        self.assertIn('Active Internet connections (only servers)', pc_net.command(pc, 'netstat -tuln', windows=False))
        self.assertIn('Kernel IP routing table', pc_net.command(pc, 'route -n', windows=False))
        self.assertIn('Kernel IP routing table', pc_net.command(pc, 'netstat -rn', windows=False))
        self.assertIn('traceroute to dns.google (8.8.8.8)', pc_net.command(pc, 'traceroute dns.google', windows=False))
        self.assertIn('commande Windows', pc_net.command(pc, 'pathping 8.8.8.8', windows=False))
        self.assertIsNone(pc_net.command(pc, 'ip addr', windows=False))

    def test_an_old_disk_or_a_stopped_lab_says_what_to_do(self):
        pc = RunningPC()
        pc.guest = lambda operation, **values: (_ for _ in ()).throw(ValueError('Guest procnet-tcp failed: unsupported operation'))
        with self.assertRaisesRegex(ValueError, 'Préparer cet ordinateur'):
            pc_net.command(pc, 'netstat', windows=True)
        pc.guest = lambda operation, **values: (_ for _ in ()).throw(ValueError('stopped'))
        with self.assertRaisesRegex(ValueError, 'démarrer le lab'):
            pc_net.command(pc, 'netstat -a', windows=True)


if __name__ == '__main__':
    unittest.main()
