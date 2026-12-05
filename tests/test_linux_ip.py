"""A Linux PC's « ip addr », « ip link » and « ifconfig » as BusyBox prints them, from a guest's « ip addr » and /proc/net/dev."""
import unittest

from network_labs.appliances import linux_ip

ADDRESSES = '''1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue qlen 1000
    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00
    inet 127.0.0.1/8 scope host lo
       valid_lft forever preferred_lft forever
    inet6 ::1/128 scope host
       valid_lft forever preferred_lft forever
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc pfifo_fast qlen 1000
    link/ether 02:4e:3a:1b:9c:00 brd ff:ff:ff:ff:ff:ff
    inet 192.168.1.10/24 brd 192.168.1.255 scope global eth0
       valid_lft forever preferred_lft forever
    inet6 fe80::4e:3aff:fe1b:9c00/64 scope link
       valid_lft forever preferred_lft forever
3: eth1: <BROADCAST,MULTICAST> mtu 1500 qdisc noop qlen 1000
    link/ether 02:4e:3a:1b:9c:01 brd ff:ff:ff:ff:ff:ff
    inet 10.0.0.5/24 scope global eth1
       valid_lft forever preferred_lft forever
'''
DEV = '''Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo:     672       8    0    0    0     0          0         0      672       8    0    0    0     0       0          0
  eth0:  123456     980    0    2    0     0          0         3     1180      12    0    0    0     0       0          0
  eth1:       0       0    0    0    0     0          0         0        0       0    0    0    0     0       0          0
'''


class IpTest(unittest.TestCase):
    def test_the_words_busybox_takes(self):
        for words, found in ((['ip', 'a'], ('address', None, None)), (['ip', 'addr', 'show', 'dev', 'eth0'], ('address', None, 'eth0')),
                             (['ip', '-4', 'a', 's', 'eth0'], ('address', '4', 'eth0')), (['ip', 'l'], ('link', None, None)),
                             (['ip', 'r'], ('route', None, None)), (['ip', 'route', 'show'], ('route', None, None)),
                             (['ip', 'n'], ('neigh', None, None)), (['ip', 'neighbor'], ('neigh', None, None))):
            self.assertEqual(linux_ip.parse(words), found, words)
        for words in (['ip'], ['ip', '-4'], ['ip', 'addr', 'add', '10.0.0.1/24', 'dev', 'eth0'], ['ip', 'link', 'set', 'eth0', 'up'],
                      ['ip', 'addr', 'show', 'dev'], ['ip', '-6', 'route'], ['ip', 'route', 'get', '10.0.0.1'], ['ping', 'a']):
            self.assertIsNone(linux_ip.parse(words), words)

    def test_one_family_one_device_or_the_links(self):
        four = linux_ip.view(ADDRESSES, family='4').splitlines()
        self.assertEqual([line.split()[0] for line in four], [word for n in '123' for word in (n + ':', 'inet', 'valid_lft')])
        six = linux_ip.view(ADDRESSES, family='6')
        self.assertNotIn('eth1', six)  # no IPv6 address: not listed, as « ip -6 addr »
        self.assertIn('    inet6 fe80::4e:3aff:fe1b:9c00/64 scope link', six)
        self.assertEqual(linux_ip.view(ADDRESSES, device='eth0', link=True),
                         '2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc pfifo_fast qlen 1000\n'
                         '    link/ether 02:4e:3a:1b:9c:00 brd ff:ff:ff:ff:ff:ff')
        self.assertEqual(linux_ip.view(ADDRESSES), ADDRESSES.rstrip())
        with self.assertRaisesRegex(ValueError, "^ip: can't find device 'eth7'$"):
            linux_ip.view(ADDRESSES, device='eth7')


class IfconfigTest(unittest.TestCase):
    def test_the_interfaces_that_are_up_by_name_with_their_counters(self):
        self.assertEqual(linux_ip.ifconfig(ADDRESSES, DEV, []), '\n'.join([
            'eth0      Link encap:Ethernet  HWaddr 02:4E:3A:1B:9C:00',
            '          inet addr:192.168.1.10  Bcast:192.168.1.255  Mask:255.255.255.0',
            '          inet6 addr: fe80::4e:3aff:fe1b:9c00/64 Scope:Link',
            '          UP BROADCAST RUNNING MULTICAST  MTU:1500  Metric:1',
            '          RX packets:980 errors:0 dropped:2 overruns:0 frame:0',
            '          TX packets:12 errors:0 dropped:0 overruns:0 carrier:0',
            '          collisions:0 txqueuelen:1000',
            '          RX bytes:123456 (120.5 KiB)  TX bytes:1180 (1.1 KiB)',
            '',
            'lo        Link encap:Local Loopback',
            '          inet addr:127.0.0.1  Mask:255.0.0.0',
            '          inet6 addr: ::1/128 Scope:Host',
            '          UP LOOPBACK RUNNING  MTU:65536  Metric:1',
            '          RX packets:8 errors:0 dropped:0 overruns:0 frame:0',
            '          TX packets:8 errors:0 dropped:0 overruns:0 carrier:0',
            '          collisions:0 txqueuelen:1000',
            '          RX bytes:672 (672.0 B)  TX bytes:672 (672.0 B)',
            '']))

    def test_a_down_port_by_name_or_with_a_and_an_unknown_one(self):
        down = linux_ip.ifconfig(ADDRESSES, DEV, ['eth1']).splitlines()
        self.assertEqual(down[1:3], ['          inet addr:10.0.0.5  Bcast:0.0.0.0  Mask:255.255.255.0',  # added without a broadcast
                                     '          BROADCAST MULTICAST  MTU:1500  Metric:1'])
        self.assertEqual([line.split()[0] for line in linux_ip.ifconfig(ADDRESSES, DEV, ['-a']).splitlines() if line[:1].strip()],
                         ['eth0', 'eth1', 'lo'])
        self.assertIn('RX packets:0 errors:0', linux_ip.ifconfig(ADDRESSES, '', []))  # a stopped lab: no traffic yet
        with self.assertRaisesRegex(ValueError, '^ifconfig: eth7: error fetching interface information: Device not found$'):
            linux_ip.ifconfig(ADDRESSES, DEV, ['eth7'])

    def test_bytes_in_the_largest_unit_reached(self):
        self.assertEqual([linux_ip._scaled(n) for n in (0, 1023, 1024, 1536, 5 * 1024 ** 2 + 1024 ** 2 // 2, 3 * 1024 ** 3)],
                         ['(0.0 B)', '(1023.0 B)', '(1.0 KiB)', '(1.5 KiB)', '(5.5 MiB)', '(3.0 GiB)'])


if __name__ == '__main__':
    unittest.main()
