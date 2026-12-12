"""The DHCP server's IOS commands: pools, excluded addresses, show, clear, the log and the
running-config."""

import unittest
from ipaddress import IPv4Interface

from helpers import Console, cable, ip, pc

from netlabs.lab import Lab

POOL = ('ip dhcp excluded-address 192.168.1.1 192.168.1.10', 'ip dhcp pool LAN',
        'network 192.168.1.0 255.255.255.0', 'default-router 192.168.1.1',
        'dns-server 8.8.8.8', 'exit')


class IosDhcpTest(unittest.TestCase):
    """R1 G0/0 - SW1 - PC1 (and PC2), on 192.168.1.0/24."""

    def setUp(self):
        lab = self.lab = Lab()
        lab.add('cisco-2911', 'R1')
        lab.add('cisco-2960', 'SW1')
        self.pc1 = lab.add('pc', 'PC1')
        cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
        cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
        self.r1 = Console(lab, 'R1')
        self.r1.type('enable', 'configure terminal', 'interface g0/0',
                     'ip address 192.168.1.1 255.255.255.0', 'no shutdown', 'exit')
        self.lab.run(2)

    def lease(self, host=None) -> None:
        (host or self.pc1).use_dhcp()
        self.lab.run(10)

    def test_a_pool_gives_the_pc_its_settings(self):
        self.r1.type(*POOL)
        self.lease()
        self.assertEqual(self.pc1.address, IPv4Interface('192.168.1.11/24'))
        self.assertEqual(self.pc1.gateway, ip('192.168.1.1'))
        self.assertEqual(self.pc1.dns, ip('8.8.8.8'))

    def test_pool_mode_prompt_and_exit(self):
        self.r1.type('ip dhcp pool LAN')
        self.assertEqual(self.r1.prompt(), 'Router(dhcp-config)#')
        self.r1.type('exit')
        self.assertEqual(self.r1.prompt(), 'Router(config)#')

    def test_a_global_command_leaves_pool_mode(self):
        self.r1.type('ip dhcp pool LAN', 'hostname R1')
        self.assertEqual(self.r1.prompt(), 'R1(config)#')

    def test_show_ip_dhcp_binding(self):
        self.r1.type(*POOL, 'end')
        self.lease()
        mac = self.pc1.nic.mac.value
        client = f'01{mac:012x}'
        client = '.'.join(client[i:i + 4] for i in range(0, 14, 4))
        self.assertEqual(self.r1.type('show ip dhcp binding'), '\n'.join([
            'Bindings from all pools not associated with VRF:',
            'IP address          Client-ID/              Lease expiration        Type',
            '                    Hardware address/',
            '                    User name',
            f'192.168.1.11        {client:<24}Mar 02 1993 12:00 AM    Automatic']))

    def test_show_ip_dhcp_pool(self):
        self.r1.type(*POOL, 'end')
        self.lease()
        self.assertEqual(self.r1.type('show ip dhcp pool LAN'), '\n'.join([
            '',
            'Pool LAN :',
            ' Utilization mark (high/low)    : 100 / 0',
            ' Subnet size (first/next)       : 0 / 0',
            ' Total addresses                : 254',
            ' Leased addresses               : 1',
            ' Pending event                  : none',
            ' 1 subnet is currently in the pool :',
            ' Current index        IP address range                    Leased addresses',
            ' 192.168.1.12         192.168.1.1      - 192.168.1.254     1']))

    def test_a_pc_using_a_pool_address_is_a_conflict_in_the_log_and_the_table(self):
        self.r1.type(*POOL, 'end')
        self.r1.log()
        pc(self.lab, 'PC2', '192.168.1.11/24')
        cable(self.lab, 'PC2', 'Ethernet', 'SW1', 'FastEthernet0/2')
        self.lab.run(1)
        self.lease()
        self.assertEqual(self.pc1.address.ip, ip('192.168.1.12'))
        self.assertIn('%DHCPD-4-PING_CONFLICT: DHCP address conflict:  server pinged '
                      '192.168.1.11.', '\n'.join(self.r1.log()))
        table = self.r1.type('show ip dhcp conflict').splitlines()
        self.assertEqual(table[0],
                         'IP address        Detection method   Detection time          VRF')
        self.assertEqual(table[1], '192.168.1.11      Ping               Mar 01 1993 12:00 AM')
        self.r1.type('clear ip dhcp conflict *')
        self.assertEqual(len(self.r1.type('show ip dhcp conflict').splitlines()), 1)

    def test_clear_ip_dhcp_binding(self):
        self.r1.type(*POOL, 'end')
        self.lease()
        self.r1.type('clear ip dhcp binding 192.168.1.11')
        self.assertNotIn('192.168.1.11', self.r1.type('show ip dhcp binding'))
        self.lease()
        self.r1.type('clear ip dhcp binding *')
        self.assertEqual(self.lab.devices['R1'].dhcp.bindings, {})

    def test_the_mask_can_be_a_prefix_length_or_left_to_the_class(self):
        server = self.lab.devices['R1'].dhcp
        self.r1.type('ip dhcp pool A', 'network 10.1.2.0 /24', 'exit')
        self.assertEqual(str(server.pools['A'].network), '10.1.2.0/24')
        self.r1.type('ip dhcp pool B', 'network 172.16.0.0', 'exit')
        self.assertEqual(str(server.pools['B'].network), '172.16.0.0/16')

    def test_a_subnet_overlapping_the_pool_s_own_is_refused(self):
        self.r1.type('ip dhcp pool LAN', 'network 10.10.10.0 255.255.255.248')
        self.assertEqual(self.r1.type('network 10.10.10.0 255.255.255.0'),
                         '% Subnet overlaps with an existing subnet [10.10.10.0, '
                         '255.255.255.248] in this pool.')

    def test_what_the_lab_refuses_it_says_in_its_own_voice(self):
        self.assertTrue(self.r1.type('ip dhcp excluded-address 10.0.0.9 10.0.0.1')
                        .startswith('Network LABS : '))
        self.r1.type('ip dhcp pool LAN')
        self.assertTrue(self.r1.type('default-router GATEWAY').startswith('Network LABS : '))
        self.assertTrue(self.r1.type('network 10.0.0.0 255.0.255.0').startswith('Network LABS'))
        self.assertTrue(self.r1.type('netbios-node-type h-node').startswith('Network LABS'))

    def test_help_lists_what_a_real_router_lists(self):
        session = self.r1.session
        self.r1.type('ip dhcp pool LAN')
        self.assertEqual(session.help('network 10.0.0.0 '), '\n'.join([
            '  /nn or A.B.C.D  Network mask or prefix length', '  <cr>']))
        self.assertEqual(session.help('dns-server 8.8.8.8 '), '\n'.join([
            "  Hostname or A.B.C.D  Server's name or IP address", '  <cr>']))
        self.assertEqual(session.help('lease 1 '), '  <0-23>  Hours\n  <cr>')
        self.r1.type('exit')
        self.assertEqual(session.help('ip dhcp excluded-address 10.0.0.1 '),
                         '  A.B.C.D  High IP address\n  <cr>')
        self.r1.type('end')
        rows = session.help('show ip dhcp ').splitlines()
        self.assertEqual([row.split()[0] for row in rows],
                         ['binding', 'conflict', 'database', 'import', 'pool', 'relay', 'server'])

    def test_a_ninth_router_is_refused(self):
        self.r1.type('ip dhcp pool LAN')
        routers = ' '.join(f'10.0.0.{n}' for n in range(1, 10))
        self.assertIn('% Invalid input detected', self.r1.type(f'default-router {routers}'))

    def test_the_running_config_section(self):
        self.r1.type(*POOL[:-1], 'domain-name lab.local', 'lease 0 2', 'exit',
                     'ip dhcp excluded-address 192.168.1.200', 'ip dhcp pool INF',
                     'lease infinite', 'end')
        text = self.r1.system.running_config()
        start = text.index('ip dhcp excluded-address')
        self.assertEqual(text[start:text.index('interface ')], '\n'.join([
            'ip dhcp excluded-address 192.168.1.1 192.168.1.10',
            'ip dhcp excluded-address 192.168.1.200',
            '!',
            'ip dhcp pool LAN',
            ' network 192.168.1.0 255.255.255.0',
            ' default-router 192.168.1.1',
            ' dns-server 8.8.8.8',
            ' domain-name lab.local',
            ' lease 0 2',
            '!',
            'ip dhcp pool INF',
            ' lease infinite',
            '!',
            '!', '']))

    def test_lease_forms_in_the_running_config(self):
        for typed, written in (('lease 7', ' lease 7'), ('lease 2 12 30', ' lease 2 12 30'),
                               ('lease 1', None), ('lease 0 0 30', ' lease 0 0 30')):
            self.r1.type('ip dhcp pool LAN', typed, 'exit')
            lines = self.r1.system.running_config().splitlines()
            leases = [line for line in lines if line.startswith(' lease')]
            self.assertEqual(leases, [] if written is None else [written], typed)

    def test_no_forms(self):
        self.r1.type(*POOL, 'ip dhcp pool LAN', 'no default-router', 'no dns-server',
                     'no network', 'exit', 'no ip dhcp excluded-address 192.168.1.1 192.168.1.10')
        server = self.lab.devices['R1'].dhcp
        pool = server.pools['LAN']
        self.assertEqual((pool.network, pool.options, server.excluded), (None, {}, []))
        self.r1.type('no ip dhcp pool LAN')
        self.assertEqual(server.pools, {})

    def test_the_configuration_reads_back(self):
        self.r1.type(*POOL[:-1], 'lease 0 8', 'end')
        text = self.r1.system.running_config().split('\n', 3)[3]
        other = Lab()
        other.add('cisco-2911', 'R1')
        copy = Console(other, 'R1')
        self.assertEqual(copy.system.boot(text), [])
        pool = other.devices['R1'].dhcp.pools['LAN']
        self.assertEqual((str(pool.network), pool.lease), ('192.168.1.0/24', (0, 8, 0)))

    def test_a_switch_keeps_the_lab_voice(self):
        console = Console(self.lab, 'SW1')
        console.type('enable', 'configure terminal')
        self.assertTrue(console.type('ip dhcp pool LAN').startswith('Network LABS : '))


if __name__ == '__main__':
    unittest.main()
