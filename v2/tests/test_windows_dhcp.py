"""ipconfig on a PC that obtains its address by DHCP: /renew, /release and /all, in English and
in French, against an IOS router's pool."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from helpers import Cmd, Console, cable

from netlabs.lab import Lab
from netlabs.vendors.windows.text import long_date

POOL = ('enable', 'configure terminal', 'interface g0/0', 'ip address 192.168.1.1 255.255.255.0',
        'no shutdown', 'exit', 'ip dhcp excluded-address 192.168.1.1 192.168.1.10',
        'ip dhcp pool LAN', 'network 192.168.1.0 255.255.255.0', 'default-router 192.168.1.1',
        'dns-server 8.8.8.8 8.8.4.4', 'domain-name lab.local', 'exit')

FRENCH_ALL = '''
Configuration IP de Windows

   Nom de l’hôte . . . . . . . . . . : PC1
   Suffixe DNS principal . . . . . . :
   Type de noeud. . . . . . . . . .  : Hybride
   Routage IP activé . . . . . . . . : Non
   Proxy WINS activé . . . . . . . . : Non
   Liste de recherche du suffixe DNS.: lab.local

Carte Ethernet Ethernet :

   Suffixe DNS propre à la connexion. . . : lab.local
   Description. . . . . . . . . . . . . . : Realtek PCIe GbE Family Controller
   Adresse physique . . . . . . . . . . . : {mac}
   DHCP activé. . . . . . . . . . . . . . : Oui
   Configuration automatique activée. . . : Oui
   Adresse IPv4. . . . . . . . . . . . . .: 192.168.1.11(préféré)
   Masque de sous-réseau. . . . . . . . . : 255.255.255.0
   Bail obtenu. . . . . . . . . . . . . . : mardi 8 octobre 2024 13:33:44
   Bail expirant. . . . . . . . . . . . . : mercredi 9 octobre 2024 13:33:44
   Passerelle par défaut. . . . . . . . . : 192.168.1.1
   Serveur DHCP . . . . . . . . . . . . . : 192.168.1.1
   Serveurs DNS. . .  . . . . . . . . . . : 8.8.8.8
                                       8.8.4.4
   NetBIOS sur Tcpip. . . . . . . . . . . : Activé
'''

ENGLISH_CARD = '''   Connection-specific DNS Suffix  . : lab.local
   Description . . . . . . . . . . . : Realtek PCIe GbE Family Controller
   Physical Address. . . . . . . . . : {mac}
   DHCP Enabled. . . . . . . . . . . : Yes
   Autoconfiguration Enabled . . . . : Yes
   IPv4 Address. . . . . . . . . . . : 192.168.1.11(Preferred)
   Subnet Mask . . . . . . . . . . . : 255.255.255.0
   Lease Obtained. . . . . . . . . . : Tuesday, October 8, 2024 1:33:44 PM
   Lease Expires . . . . . . . . . . : Wednesday, October 9, 2024 1:33:44 PM
   Default Gateway . . . . . . . . . : 192.168.1.1
   DHCP Server . . . . . . . . . . . : 192.168.1.1
   DNS Servers . . . . . . . . . . . : 8.8.8.8
                                       8.8.4.4
   NetBIOS over Tcpip. . . . . . . . : Enabled
'''

FRENCH_RENEWED = '''
Configuration IP de Windows


Carte Ethernet Ethernet :

   Suffixe DNS propre à la connexion. . . : lab.local
   Adresse IPv4. . . . . . . . . . . . . .: 192.168.1.11
   Masque de sous-réseau. . . . . . . . . : 255.255.255.0
   Passerelle par défaut. . . . . . . . . : 192.168.1.1
'''

ENGLISH_RELEASED = '''
Windows IP Configuration


Ethernet adapter Ethernet:

   Connection-specific DNS Suffix  . :
   Default Gateway . . . . . . . . . :
'''

TITLE = '\nWindows IP Configuration\n\n'
TIMED_OUT = ('An error occurred while renewing interface Ethernet : unable to contact your DHCP '
             'server. Request has timed out.\n')
NO_ADAPTER = ('The operation failed as no adapter is in the state permissible for\n'
              'this operation.\n')
APIPA = ('Network LABS : aucun serveur DHCP n’a répondu : Windows se donnerait une adresse '
         '169.254.x.x (APIPA), que ce labo ne simule pas.\n')


class WindowsDhcpTest(unittest.TestCase):
    """R1 G0/0 - SW1 - PC1; R1 has no pool until a test types it."""

    def setUp(self):
        lab = self.lab = Lab()
        lab.add('cisco-2911', 'R1')
        lab.add('cisco-2960', 'SW1')
        self.pc1 = lab.add('pc', 'PC1')
        cable(lab, 'R1', 'GigabitEthernet0/0', 'SW1', 'GigabitEthernet0/1')
        self.link = cable(lab, 'PC1', 'Ethernet', 'SW1', 'FastEthernet0/1')
        self.r1 = Console(lab, 'R1')
        self.r1.type(*POOL[:6])
        lab.run(2)

    def cmd(self, language: str = 'en') -> Cmd:
        return Cmd(self.lab, 'PC1', language)

    def leased(self, language: str = 'en', *pool: str) -> Cmd:
        """A pool on R1, PC1 on DHCP, and a window whose clock read 13:33:44 on
        8 October 2024 when the lease came."""
        self.r1.type(*POOL[6:], *pool)
        self.pc1.use_dhcp()
        self.lab.run(10)
        cmd = self.cmd(language)
        cmd.session.system.epoch = (datetime(2024, 10, 8, 13, 33, 44)
                                    - timedelta(microseconds=self.pc1.dhcp.lease.obtained))
        return cmd

    def mac(self) -> str:
        return self.pc1.nic.mac.windows()

    def test_ipconfig_all_in_french_as_a_real_windows_prints_it(self):
        self.assertEqual(self.leased('fr').type('ipconfig /all'),
                         FRENCH_ALL.format(mac=self.mac()))

    def test_ipconfig_all_in_english_with_the_lease(self):
        text = self.leased().type('ipconfig /all')
        self.assertIn('   DNS Suffix Search List. . . . . . : lab.local\n', text)
        self.assertTrue(text.endswith(ENGLISH_CARD.format(mac=self.mac())), text)

    def test_renew_waits_for_the_server_then_prints_plain_ipconfig(self):
        self.r1.type(*POOL[6:])
        self.pc1.use_dhcp()  # its first DHCPDISCOVER is on its way
        cmd = self.cmd('fr')
        reply = cmd.session.execute('ipconfig /renew')
        self.assertEqual(reply.text, '')  # nothing before DHCP answers
        self.assertFalse(reply.job.done)
        self.lab.run_while(lambda: not reply.job.done)
        self.assertEqual(reply.job.take(), FRENCH_RENEWED)
        self.assertEqual(cmd.type('ipconfig'), FRENCH_RENEWED)

    def test_renew_without_a_server_times_out_after_a_minute(self):
        self.pc1.use_dhcp()
        cmd = self.cmd()
        started = self.lab.clock.now
        self.assertEqual(cmd.type('ipconfig/renew'), TITLE + TIMED_OUT)
        waited = (self.lab.clock.now - started) / 1_000_000 - 3  # Cmd waits 3 s after
        self.assertTrue(55 < waited < 65, waited)
        text = cmd.type('ipconfig')
        self.assertTrue(text.endswith('   Default Gateway . . . . . . . . . :\n\n' + APIPA))

    def test_french_errors_are_said_by_the_lab(self):
        self.pc1.use_dhcp()
        self.assertEqual(self.cmd('fr').type('ipconfig /renew'),
                         '\nConfiguration IP de Windows\n\nNetwork LABS : aucun serveur DHCP '
                         'n’a répondu à la carte Ethernet (le message de Windows en français '
                         'n’est pas vérifié).\n')

    def test_release_gives_the_address_back(self):
        cmd = self.leased()
        router = self.lab.devices['R1']
        self.assertEqual(len(router.dhcp.bindings), 1)
        self.assertEqual(cmd.type('ipconfig /release'), ENGLISH_RELEASED)
        self.assertEqual(router.dhcp.bindings, {})
        self.assertIsNone(self.pc1.address)
        self.assertEqual(cmd.type('ipconfig /release'),
                         TITLE + 'IP Address for adapter Ethernet has already been released.\n')
        self.assertNotIn('APIPA', cmd.type('ipconfig'))  # a released card waits for /renew
        self.assertIn('192.168.1.11', cmd.type('ipconfig /renew'))

    def test_a_card_with_a_fixed_address(self):
        self.pc1.configure(None)
        cmd = self.cmd()
        self.assertEqual(cmd.type('ipconfig /renew'), TITLE + NO_ADAPTER)
        self.assertEqual(cmd.type('ipconfig /release'), TITLE + NO_ADAPTER)
        self.assertEqual(cmd.type('ipconfig /renew Ethernet'),
                         TITLE + 'Adapter Ethernet is not enabled for DHCP.\n')
        self.assertEqual(cmd.type('ipconfig /renew "Eth*"'),
                         TITLE + 'Adapter Ethernet is not enabled for DHCP.\n')
        self.assertIn('DHCP Enabled. . . . . . . . . . . : No', cmd.type('ipconfig /all'))

    def test_an_unknown_card_name(self):
        self.pc1.use_dhcp()
        self.assertEqual(self.cmd().type('ipconfig /renew Wi-Fi'), TITLE + NO_ADAPTER)

    def test_a_card_without_its_cable(self):
        cmd = self.leased()
        self.lab.unplug(self.link)
        self.assertEqual(cmd.type('ipconfig /renew'), TITLE + 'No operation can be performed '
                         'on Ethernet while it has its media disconnected.\n')
        text = cmd.type('ipconfig /all')
        self.assertIn('   Media State . . . . . . . . . . . : Media disconnected\n'
                      '   Connection-specific DNS Suffix  . : lab.local\n', text)
        self.assertNotIn('Lease', text)

    def test_ctrl_c_stops_ipconfig_not_dhcp(self):
        self.pc1.use_dhcp()
        reply = self.cmd().session.execute('ipconfig /renew')
        self.lab.run(5)
        reply.job.abort()
        self.assertEqual(reply.job.take(), '^C')
        self.r1.type(*POOL[6:])
        self.lab.run(60)
        self.assertEqual(str(self.pc1.address), '192.168.1.11/24')

    def test_two_gateways_and_an_endless_lease(self):
        cmd = self.leased('en', 'ip dhcp pool LAN', 'default-router 192.168.1.1 192.168.1.2',
                          'lease infinite', 'exit')
        cmd.type('ipconfig /renew')
        lease = self.pc1.dhcp.lease
        cmd.session.system.epoch = (datetime(2022, 12, 12, 19, 42, 31)
                                    - timedelta(microseconds=lease.obtained))
        text = cmd.type('ipconfig /all')
        self.assertIn('   Default Gateway . . . . . . . . . : 192.168.1.1\n'
                      '                                       192.168.1.2\n', text)
        # 2^32 - 1 seconds later, as Windows dates an endless lease
        self.assertIn('Lease Expires . . . . . . . . . . : Friday, January 19, 2159 '
                      '2:10:46 AM\n', text)

    def test_long_dates(self):
        moment = datetime(2020, 1, 16, 0, 4, 30)
        self.assertEqual(long_date('fr', moment), 'jeudi 16 janvier 2020 00:04:30')
        self.assertEqual(long_date('en', moment), 'Thursday, January 16, 2020 12:04:30 AM')
        self.assertEqual(long_date('en', moment.replace(hour=12)),
                         'Thursday, January 16, 2020 12:04:30 PM')


if __name__ == '__main__':
    unittest.main()
