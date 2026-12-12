"""A device's window: the IOS form writes IOS commands, the PC form sets Windows' IPv4
settings, the Command Prompt closes and opens again. Skipped where Python has no Tk, or where
there is no screen."""

from __future__ import annotations

import importlib.util
import unittest
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path

if importlib.util.find_spec('tkinter') is None:
    raise unittest.SkipTest('this Python has no tkinter')

import tkinter

from helpers import FakeInternet, tk_root

from netlabs.ui.app import App
from netlabs.ui.text import INTERNET, PC, PC_ERRORS
from netlabs.world.probes import Nowhere, World

SAMPLES = Path(__file__).resolve().parent.parent / 'labs'


class WindowCase(unittest.TestCase):
    sample = ''

    def setUp(self):
        self.root = tk_root()
        self.addCleanup(self._close)
        self.app = App(self.root, running=False)
        self.app.open_sample(SAMPLES / self.sample)

    def _close(self):
        try:
            self.root.destroy()
        except tkinter.TclError:
            pass

    def form_of(self, name: str, part: int = 0):
        window = self.app.open_device(name)
        window.tabs.select(window.form)
        form = window.form
        if hasattr(form, 'menu'):
            form.menu.selection_clear(0, 'end')
            form.menu.selection_set(part)
            form.show()
            return form, form.parts[part]
        return form, None


class RouterFormTest(WindowCase):
    sample = '02-deux-reseaux.netlab'

    def test_hostname(self):
        form, general = self.form_of('R1')
        general.hostname.set('Bureau')
        general.apply()
        self.assertEqual(form.transcript_text(), 'R1#configure terminal\n'
                                                 'Enter configuration commands, one per line.  '
                                                 'End with CNTL/Z.\n'
                                                 'R1(config)#hostname Bureau\n'
                                                 'Bureau(config)#end')
        self.assertEqual(self.app.project.devices['R1'].hostname, 'Bureau')
        self.assertTrue(self.app.modified)
        console = self.app.windows['R1'].terminal
        self.app.project.lab.run(2)
        self.app.poll()
        console.type('\n')
        self.assertTrue(console.contents().endswith('Bureau>'))
        self.assertNotIn('CONFIG_I', console.contents())  # the form is no console line

    def test_an_interface(self):
        form, part = self.form_of('R1', 1)
        part.name.set('GigabitEthernet0/2')
        part.refresh()
        self.assertEqual((part.address.get(), part.enabled.get()), ('', False))
        part.address.set('10.9.9.1')
        part.mask.set('255.255.255.0')
        part.description.set('vers le labo 2')
        part.enabled.set(True)
        part.apply()
        lines = form.transcript_text().splitlines()
        self.assertEqual(lines[2:], ['R1(config)#interface GigabitEthernet0/2',
                                     'R1(config-if)#ip address 10.9.9.1 255.255.255.0',
                                     'R1(config-if)#description vers le labo 2',
                                     'R1(config-if)#no shutdown',
                                     'R1(config-if)#end'])
        router = self.app.project.devices['R1']
        self.assertEqual(router.interface('GigabitEthernet0/2').address,
                         IPv4Interface('10.9.9.1/24'))
        self.assertFalse(router.ports['GigabitEthernet0/2'].shutdown)

    def test_what_ios_refuses_shows_in_the_transcript(self):
        form, part = self.form_of('R1', 1)
        part.name.set('GigabitEthernet0/2')
        part.refresh()
        part.address.set('10.9.9.1')
        part.mask.set('255.0.255.0')
        part.apply()
        self.assertIn('R1(config-if)#ip address 10.9.9.1 255.0.255.0\n'
                      'Bad mask 0xFF00FF00 for address 10.9.9.1', form.transcript_text())
        self.assertIsNone(self.app.project.devices['R1'].interface('GigabitEthernet0/2').address)

    def test_static_routes(self):
        form, routes = self.form_of('R1', 2)
        routes.network.set('10.50.0.0')
        routes.mask.set('255.255.0.0')
        routes.next_hop.set('192.168.2.10')
        routes.apply()
        self.assertEqual(routes.listing.get(0, 'end'), ('10.50.0.0 255.255.0.0 192.168.2.10',))
        routes.listing.selection_set(0)
        routes.remove()
        self.assertIn('R1(config)#no ip route 10.50.0.0 255.255.0.0 192.168.2.10',
                      form.transcript_text())
        self.assertEqual(routes.listing.get(0, 'end'), ())


class SwitchFormTest(WindowCase):
    sample = '03-vlans-et-routeur.netlab'

    def test_a_port(self):
        form, port = self.form_of('SW1', 1)
        port.name.set('FastEthernet0/5')
        port.refresh()
        port.vlan.set('20')
        port.apply()
        self.assertIn('SW1(config-if)#switchport access vlan 20', form.transcript_text())
        self.assertEqual(self.app.project.devices['SW1'].switchports['FastEthernet0/5']
                         .access_vlan, 20)

    def test_vlans(self):
        form, vlans = self.form_of('SW1', 2)
        vlans.number.set('30')
        vlans.vlan_name.set('INVITES')
        vlans.apply()
        self.assertEqual(self.app.project.devices['SW1'].vlans[30], 'INVITES')
        self.assertIn('30    INVITES', vlans.listing.get(0, 'end'))
        vlans.listing.selection_set(vlans.shown.index(30))
        vlans.remove()
        self.assertNotIn(30, self.app.project.devices['SW1'].vlans)

    def test_management(self):
        form, management = self.form_of('SW1', 3)
        management.address.set('192.168.10.2')
        management.mask.set('255.255.255.0')
        management.gateway.set('192.168.10.1')
        management.apply()
        lines = form.transcript_text().splitlines()
        self.assertEqual(lines[2:], ['SW1(config)#interface Vlan1',
                                     'SW1(config-if)#ip address 192.168.10.2 255.255.255.0',
                                     'SW1(config-if)#no shutdown',
                                     'SW1(config-if)#exit',
                                     'SW1(config)#ip default-gateway 192.168.10.1',
                                     'SW1(config)#end'])
        self.assertEqual(self.app.project.devices['SW1'].stack.gateway,
                         IPv4Address('192.168.10.1'))


class PcWindowTest(WindowCase):
    sample = '01-deux-pc.netlab'

    def test_settings(self):
        form, _ = self.form_of('PC1')
        self.assertEqual(form.values['address'].get(), '192.168.1.10')
        form.values['address'].set('192.168.1.300')
        self.assertFalse(form.apply())
        self.assertEqual(form.message.cget('text'),
                         PC_ERRORS['address'].format(value='192.168.1.300'))
        form.values['address'].set('192.168.1.255')
        self.assertFalse(form.apply())
        self.assertIn('diffusion', form.message.cget('text'))
        form.values['address'].set('192.168.1.20')
        form.values['gateway'].set('10.0.0.1')
        self.assertTrue(form.apply())
        self.assertIn('n’est pas dans le réseau 192.168.1.0/24', form.message.cget('text'))
        self.assertEqual(self.app.project.devices['PC1'].address,
                         IPv4Interface('192.168.1.20/24'))
        self.assertTrue(self.app.modified)
        form.values['gateway'].set('')
        self.assertTrue(form.apply())
        self.assertEqual(form.message.cget('text'), PC['applied'])

    def test_obtaining_the_address_automatically(self):
        form, _ = self.form_of('PC1')
        pc = self.app.project.devices['PC1']
        form.mode.set('automatic')
        form._mode_changed()
        self.assertEqual(form.values['address'].get(), '')
        self.assertTrue(form.entries['address'].instate(['disabled']))
        form.mode.set('manual')
        form._mode_changed()
        self.assertEqual(form.values['address'].get(), '192.168.1.10')  # what was there
        form.mode.set('automatic')
        form._mode_changed()
        self.assertTrue(form.apply())
        self.assertEqual(form.message.cget('text'), PC['applied_dhcp'])
        self.assertTrue(pc.dhcp.enabled)
        self.assertIsNone(pc.address)  # no DHCP server in this lab
        self.assertTrue(self.app.modified)
        form.refresh()
        self.assertEqual((form.mode.get(), form.values['gateway'].get()), ('automatic', ''))
        form.mode.set('manual')
        form._mode_changed()
        self.assertEqual(form.values['address'].get(), '')  # empty, as in Windows
        self.assertFalse(form.entries['address'].instate(['disabled']))
        form.values['address'].set('192.168.1.30')
        form.values['mask'].set('255.255.255.0')
        self.assertTrue(form.apply())
        self.assertFalse(pc.dhcp.enabled)
        self.assertEqual(pc.address, IPv4Interface('192.168.1.30/24'))

    def test_the_class_mask_is_offered(self):
        form, _ = self.form_of('PC1')
        form.values['address'].set('10.1.2.3')
        form.values['mask'].set('')
        form._fill_mask()
        self.assertEqual(form.values['mask'].get(), '255.0.0.0')

    def test_language_and_exit(self):
        window = self.app.open_device('PC1')
        window.tabs.select(window.console)
        window.form.language.set('en')
        window.form._language_changed()
        self.assertTrue(window.terminal.contents().startswith('Microsoft Windows [Version '))
        self.assertEqual(self.app.project.systems['PC1'].language, 'en')
        window.terminal.type('exit\n')
        self.assertEqual(window.console.closed.winfo_manager(), 'pack')
        self.assertEqual(window.terminal.winfo_manager(), '')
        window.console.reopen()
        self.assertEqual(window.terminal.winfo_manager(), 'pack')
        self.assertTrue(window.terminal.contents().endswith('C:\\Users\\Student>'))


class InternetWindowTest(WindowCase):
    sample = '06-internet.netlab'

    def setUp(self):
        super().setUp()
        self.node = self.app.project.devices['Internet']
        self.node.world = World(FakeInternet(), threads=False)

    def test_address_status_and_router_commands(self):
        form, _ = self.form_of('Internet')
        self.assertEqual((form.values['address'].get(), form.values['mask'].get()),
                         ('203.0.113.1', '255.255.255.0'))
        self.assertEqual(form.status.cget('text'),
                         INTERNET['online'].format(prober=FakeInternet.name))
        self.node.world = World(FakeInternet(udp=False), threads=False)
        form.refresh()
        self.assertEqual(form.status.cget('text').splitlines()[1], INTERNET['udp-as-echo'])
        commands = form.commands.get('1.0', 'end')
        self.assertIn(' ip address 203.0.113.2 255.255.255.0\n', commands)
        self.assertIn('ip route 0.0.0.0 0.0.0.0 203.0.113.1\n', commands)
        form.values['address'].set('100.64.0.1')
        form.values['mask'].set('255.255.255.252')
        self.assertTrue(form.apply())
        self.assertEqual(self.node.address, IPv4Interface('100.64.0.1/30'))
        self.assertIn(' ip address 100.64.0.2 255.255.255.252\n',
                      form.commands.get('1.0', 'end'))
        self.assertTrue(self.app.modified)
        form.values['address'].set('100.64.0.3')
        self.assertFalse(form.apply())
        self.assertEqual(form.message.cget('text'), INTERNET['network-or-broadcast'].format(
            address='100.64.0.3/30', network='100.64.0.0/30'))
        form.values['mask'].set('')
        self.assertFalse(form.apply())
        self.assertEqual(form.message.cget('text'), PC_ERRORS['mask-missing'])

    def test_without_real_probes_it_says_why(self):
        self.node.world = World(Nowhere(['socket ping (Linux) : Permission denied']),
                                threads=False)
        form, _ = self.form_of('Internet')
        self.assertTrue(form.status.cget('text').startswith(INTERNET['offline'].format(
            reason='socket ping (Linux) : Permission denied')))
        window = self.app.windows['Internet']
        self.assertIsNone(window.terminal)
        window.poll()
        window.destroy()


if __name__ == '__main__':
    unittest.main()
