"""The Command Prompt of a Windows PC: what each command prints, in French and in English."""

from __future__ import annotations

import unittest

from helpers import Cmd, cable, pc, two_lans
from netlabs.lab import Lab
from netlabs.vendors.windows.text import ENGLISH_FIELDS

FRENCH_IPCONFIG = '''
Configuration IP de Windows


Carte Ethernet Ethernet :

   Suffixe DNS propre à la connexion. . . :
   Adresse IPv4. . . . . . . . . . . . . .: 192.168.1.10
   Masque de sous-réseau. . . . . . . . . : 255.255.255.0
   Passerelle par défaut. . . . . . . . . : 192.168.1.1
'''

ENGLISH_IPCONFIG_ALL = '''
Windows IP Configuration

   Host Name . . . . . . . . . . . . : PC1
   Primary Dns Suffix  . . . . . . . :
   Node Type . . . . . . . . . . . . : Hybrid
   IP Routing Enabled. . . . . . . . : No
   WINS Proxy Enabled. . . . . . . . : No

Ethernet adapter Ethernet:

   Connection-specific DNS Suffix  . :
   Description . . . . . . . . . . . : Realtek PCIe GbE Family Controller
   Physical Address. . . . . . . . . : {mac}
   DHCP Enabled. . . . . . . . . . . : No
   Autoconfiguration Enabled . . . . : Yes
   IPv4 Address. . . . . . . . . . . : 192.168.1.10(Preferred)
   Subnet Mask . . . . . . . . . . . : 255.255.255.0
   Default Gateway . . . . . . . . . : 192.168.1.1
   NetBIOS over Tcpip. . . . . . . . : Enabled
'''

ENGLISH_DISCONNECTED = '''
Windows IP Configuration


Ethernet adapter Ethernet:

   Media State . . . . . . . . . . . : Media disconnected
   Connection-specific DNS Suffix  . :
'''

ARP_TABLE = '''
Interface: 192.168.1.10 --- 0x2
  Internet Address      Physical Address      Type
  192.168.1.1           {gateway}     dynamic
  192.168.1.255         ff-ff-ff-ff-ff-ff     static
  224.0.0.22            01-00-5e-00-00-16     static
  224.0.0.251           01-00-5e-00-00-fb     static
  224.0.0.252           01-00-5e-00-00-fc     static
  239.255.255.250       01-00-5e-7f-ff-fa     static
  255.255.255.255       ff-ff-ff-ff-ff-ff     static
'''

PING_GATEWAY = '''
Pinging 192.168.1.1 with 32 bytes of data:
Reply from 192.168.1.1: bytes=32 time<1ms TTL=255
Reply from 192.168.1.1: bytes=32 time<1ms TTL=255
Reply from 192.168.1.1: bytes=32 time<1ms TTL=255
Reply from 192.168.1.1: bytes=32 time<1ms TTL=255

Ping statistics for 192.168.1.1:
    Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),
Approximate round trip times in milli-seconds:
    Minimum = 0ms, Maximum = 0ms, Average = 0ms
'''

# The router drops the first echo while it asks ARP for PC2, as a real Cisco router does.
FRENCH_PING_ACROSS = '''
Envoi d’une requête 'Ping'  192.168.2.10 avec 32 octets de données :
Délai d’attente de la demande dépassé.
Réponse de 192.168.2.10 : octets=32 temps<1ms TTL=127
Réponse de 192.168.2.10 : octets=32 temps<1ms TTL=127
Réponse de 192.168.2.10 : octets=32 temps<1ms TTL=127

Statistiques Ping pour 192.168.2.10:
    Paquets : envoyés = 4, reçus = 3, perdus = 1 (perte 25%),
Durée approximative des boucles en millisecondes :
    Minimum = 0ms, Maximum = 0ms, Moyenne = 0ms
'''

# Windows counts its own « Destination host unreachable » as received, and prints no times.
LOCAL_UNREACHABLE = '''
Pinging 192.168.1.50 with 32 bytes of data:
Reply from 192.168.1.10: Destination host unreachable.
Reply from 192.168.1.10: Destination host unreachable.
Reply from 192.168.1.10: Destination host unreachable.
Reply from 192.168.1.10: Destination host unreachable.

Ping statistics for 192.168.1.50:
    Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),
'''

NO_GATEWAY = '''
Pinging 192.168.2.10 with 32 bytes of data:
PING: transmit failed. General failure.
PING: transmit failed. General failure.
PING: transmit failed. General failure.
PING: transmit failed. General failure.

Ping statistics for 192.168.2.10:
    Packets: Sent = 4, Received = 0, Lost = 4 (100% loss),
'''

TRACERT = '''
Tracing route to 192.168.2.10 over a maximum of 30 hops

  1    <1 ms    <1 ms    <1 ms  192.168.1.1
  2    <1 ms    <1 ms    <1 ms  192.168.2.10

Trace complete.
'''

TRACERT_NO_NETWORK = '''
Détermination de l’itinéraire vers 10.1.1.1 avec un maximum de 30 sauts.

  1    <1 ms    <1 ms    <1 ms  192.168.1.1
  2  192.168.1.1  rapports : Impossible de joindre le réseau de destination.

Itinéraire déterminé.
'''

TRACERT_NO_HOST = '''
Tracing route to 192.168.1.50 over a maximum of 30 hops

  1  192.168.1.10  reports: Destination host unreachable.

Trace complete.
'''


def lab_with_two_lans() -> Lab:
    lab = Lab()
    two_lans(lab)
    return lab


class WindowTest(unittest.TestCase):
    def test_the_window_opens_on_the_version_then_the_prompt(self):
        lab = lab_with_two_lans()
        french, english = Cmd(lab, 'PC1').session, Cmd(lab, 'PC2', 'en').session
        self.assertEqual(french.start().text, 'Microsoft Windows [version 10.0.22631.2861]\n'
                                              '(c) Microsoft Corporation. Tous droits réservés.\n')
        self.assertEqual(french.prompt(), 'C:\\Users\\Etudiant>')
        self.assertEqual(english.start().text, 'Microsoft Windows [Version 10.0.22631.2861]\n'
                                               '(c) Microsoft Corporation. All rights reserved.\n')
        self.assertEqual(english.prompt(), 'C:\\Users\\Student>')

    def test_unknown_commands_as_cmd_says_them(self):
        lab = lab_with_two_lans()
        self.assertEqual(Cmd(lab, 'PC1').type('foo bar'),
                         "'foo' n’est pas reconnu en tant que commande interne\nou externe, un "
                         'programme exécutable ou un fichier de commandes.\n')
        # Telnet is not installed on Windows 10 and 11 unless the student adds it.
        self.assertEqual(Cmd(lab, 'PC2', 'en').type('telnet 192.168.1.1'),
                         "'telnet' is not recognized as an internal or external command,\n"
                         'operable program or batch file.\n')

    def test_the_lab_speaks_for_what_it_does_not_simulate(self):
        cmd = Cmd(lab_with_two_lans(), 'PC1', 'en')
        self.assertTrue(cmd.type('netstat -an').startswith('Network LABS : « netstat »'))
        self.assertTrue(cmd.type('ping').startswith('Network LABS : tapez ping suivi'))
        self.assertIn('LLMNR et NetBIOS', cmd.type('ping PC2'))  # no dot, no DNS suffix
        self.assertIn('n’est pas une adresse IPv4', cmd.type('ping 192.168.1.300'))
        self.assertIn('l’option -n va de 1 à 4294967295', cmd.type('ping -n 0 192.168.1.1'))
        self.assertIn('« ipconfig /release »', cmd.type('ipconfig /flushdns'))
        self.assertEqual(cmd.type('help'), 'Network LABS : commandes simulées sur ce PC : '
                         'arp -a, cls, exit, hostname, ipconfig [/all | /renew | /release], '
                         'nslookup nom [serveur], ping, tracert, ver.\n')

    def test_small_commands(self):
        cmd = Cmd(lab_with_two_lans(), 'PC1')
        self.assertEqual(cmd.type('hostname'), 'PC1\n')
        self.assertEqual(cmd.type('VER'), '\nMicrosoft Windows [version 10.0.22631.2861]\n')
        self.assertTrue(cmd.session.execute('cls').clear)
        self.assertTrue(cmd.session.execute('exit').closed)
        self.assertNotIn(cmd.session, cmd.session.system.sessions)


class IpconfigTest(unittest.TestCase):
    def test_french_ipconfig(self):
        self.assertEqual(Cmd(lab_with_two_lans(), 'PC1').type('ipconfig'), FRENCH_IPCONFIG)

    def test_english_ipconfig_all(self):
        lab = lab_with_two_lans()
        cmd = Cmd(lab, 'PC1', 'en')
        mac = lab.devices['PC1'].nic.mac.windows()
        self.assertEqual(cmd.type('ipconfig /all'), ENGLISH_IPCONFIG_ALL.format(mac=mac))
        self.assertEqual(cmd.type('ipconfig/all'), ENGLISH_IPCONFIG_ALL.format(mac=mac))
        self.assertEqual(cmd.type('IPCONFIG -ALL'), ENGLISH_IPCONFIG_ALL.format(mac=mac))

    def test_a_card_without_its_cable(self):
        lab = lab_with_two_lans()
        lab.unplug(lab.port('PC1', 'Ethernet').link)
        cmd = Cmd(lab, 'PC1', 'en')
        self.assertEqual(cmd.type('ipconfig'), ENGLISH_DISCONNECTED)
        self.assertEqual(cmd.type('arp -a'), 'No ARP Entries Found.\n')

    def test_english_labels_put_the_colon_on_one_column(self):
        self.assertEqual({len(label) for label in ENGLISH_FIELDS.values()}, {39})


class ArpTest(unittest.TestCase):
    def test_arp_a_after_a_ping_to_the_gateway(self):
        lab = lab_with_two_lans()
        cmd = Cmd(lab, 'PC1', 'en')
        gateway = lab.port('R1', 'GigabitEthernet0/0').mac.windows().lower()
        cmd.type('ping 192.168.1.1')
        self.assertEqual(cmd.type('arp -a'), ARP_TABLE.format(gateway=gateway))
        self.assertEqual(cmd.type('arp -a 192.168.1.2'), 'No ARP Entries Found.\n')
        self.assertEqual(Cmd(lab, 'PC1').type('arp -a 192.168.1.99'),
                         'Aucune entrée ARP trouvée.\n')


class PingTest(unittest.TestCase):
    def test_ping_the_gateway(self):
        self.assertEqual(Cmd(lab_with_two_lans(), 'PC1', 'en').type('ping 192.168.1.1'),
                         PING_GATEWAY)

    def test_french_ping_across_the_router(self):
        self.assertEqual(Cmd(lab_with_two_lans(), 'PC1').type('ping 192.168.2.10'),
                         FRENCH_PING_ACROSS)

    def test_no_answer_to_arp_on_the_local_network(self):
        lab = lab_with_two_lans()
        cmd = Cmd(lab, 'PC1', 'en')
        self.assertEqual(cmd.type('ping 192.168.1.50'), LOCAL_UNREACHABLE)
        reply = cmd.session.execute('ping -n 1 192.168.1.50')
        lab.run(2.9)  # three ARP requests, one second apart
        self.assertEqual(reply.job.take(), '')
        lab.run(0.2)
        self.assertTrue(reply.job.take().startswith(
            'Reply from 192.168.1.10: Destination host unreachable.\n\nPing statistics'))

    def test_no_default_gateway(self):
        lab = lab_with_two_lans()
        pc(lab, 'PC3', '192.168.1.20/24')
        cable(lab, 'PC3', 'Ethernet', 'SW1', 'FastEthernet0/2')
        self.assertEqual(Cmd(lab, 'PC3', 'en').type('ping 192.168.2.10'), NO_GATEWAY)

    def test_ping_until_control_c(self):
        lab = lab_with_two_lans()
        cmd = Cmd(lab, 'PC1', 'en')
        reply = cmd.session.execute('ping -t 192.168.1.1')
        lab.run(3.5)
        reply.job.abort()
        self.assertTrue(reply.job.done)
        self.assertEqual(reply.job.take().split('\n')[-7:], [
            '', 'Ping statistics for 192.168.1.1:',
            '    Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),',
            'Approximate round trip times in milli-seconds:',
            '    Minimum = 0ms, Maximum = 0ms, Average = 0ms', 'Control-C', '^C'])

    def test_options_and_special_addresses(self):
        cmd = Cmd(lab_with_two_lans(), 'PC1', 'en')
        text = cmd.type('PING.EXE -l 1000 -n 1 192.168.1.1')
        self.assertIn('Pinging 192.168.1.1 with 1000 bytes of data:', text)
        self.assertIn('Reply from 192.168.1.1: bytes=1000 time<1ms TTL=255', text)
        self.assertIn('Reply from 127.0.0.1: bytes=32 time<1ms TTL=128',
                      cmd.type('ping 127.0.0.1 -n 1'))
        text = cmd.type('ping -i 1 192.168.2.10')
        self.assertEqual(text.count('Reply from 192.168.1.1: TTL expired in transit.'), 4)
        self.assertIn('Sent = 4, Received = 4, Lost = 0 (0% loss)', text)


class TracertTest(unittest.TestCase):
    def test_tracert_to_the_other_lan(self):
        cmd = Cmd(lab_with_two_lans(), 'PC1', 'en')
        cmd.type('ping 192.168.2.10')  # the router learns PC2's MAC address first
        self.assertEqual(cmd.type('tracert 192.168.2.10'), TRACERT)

    def test_a_router_without_a_route(self):
        self.assertEqual(Cmd(lab_with_two_lans(), 'PC1').type('tracert 10.1.1.1'),
                         TRACERT_NO_NETWORK)

    def test_no_answer_to_arp(self):
        self.assertEqual(Cmd(lab_with_two_lans(), 'PC1', 'en').type('tracert 192.168.1.50'),
                         TRACERT_NO_HOST)

    def test_maximum_hops(self):
        text = Cmd(lab_with_two_lans(), 'PC1', 'en').type('tracert -d -h 1 192.168.2.10')
        self.assertIn('over a maximum of 1 hops', text)
        self.assertIn('  1    <1 ms    <1 ms    <1 ms  192.168.1.1\n\nTrace complete.', text)


if __name__ == '__main__':
    unittest.main()
