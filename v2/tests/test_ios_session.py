"""IOS console life: passwords, logout, log messages, saving, erasing and reloading."""

import unittest

from helpers import Console, cable, two_lans

from netlabs.lab import Lab

IDLE = '\nRouter con0 is now available\n\n\n\n\n\nPress RETURN to get started.'


class PasswordTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-2911', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal')

    def test_enable_secret_asks_three_times(self):
        self.r1.type('enable secret cisco', 'end', 'disable')
        self.r1.type('enable')
        self.assertEqual(self.r1.prompt(), 'Password: ')
        self.assertTrue(self.r1.session.hidden)
        self.assertEqual(self.r1.type('wrong', 'wrong'), '')
        self.assertEqual(self.r1.type('wrong'), '% Bad secrets')
        self.assertEqual(self.r1.prompt(), 'Router>')
        self.r1.type('enable', 'cisco')
        self.assertEqual(self.r1.prompt(), 'Router#')

    def test_the_secret_wins_over_the_password(self):
        self.r1.type('enable password class', 'enable secret cisco', 'end', 'disable')
        self.r1.type('enable', 'class')
        self.assertEqual(self.r1.prompt(), 'Password: ')
        self.r1.type('cisco')
        self.assertEqual(self.r1.prompt(), 'Router#')

    def test_the_console_asks_its_password_after_logout(self):
        self.r1.type('line console 0', 'password class', 'login', 'end')
        reply = self.r1.session.execute('exit')
        self.assertTrue(reply.closed)
        self.assertEqual(reply.text, IDLE)
        self.assertEqual(self.r1.session.start().text, '\nUser Access Verification\n')
        self.assertEqual(self.r1.prompt(), 'Password: ')
        self.r1.type('class')
        self.assertEqual(self.r1.prompt(), 'Router>')

    def test_login_without_a_password_is_disabled(self):
        self.r1.type('line console 0')
        self.assertEqual(self.r1.type('login'),
                         "% Login disabled on line 0, until 'password' is set")

    def test_password_encryption_hides_the_passwords(self):
        self.r1.type('enable password cisco', 'line vty 0 4', 'password cisco', 'exit',
                     'service password-encryption', 'end')
        text = self.r1.type('show running-config')
        self.assertIn('\nservice password-encryption\n', text)
        self.assertRegex(text, r'\nenable password 7 [0-9A-F]+\n')
        self.assertRegex(text, r'\nline vty 0 4\n password 7 [0-9A-F]+\n login\n')
        self.assertNotIn('cisco', text)

    def test_type7_text_reads_back(self):
        self.r1.type('enable password 7 0822455D0A16', 'end', 'disable', 'enable')
        self.r1.type('cisco')
        self.assertEqual(self.r1.prompt(), 'Router#')


class SaveTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        self.lab.add('cisco-2911', 'R1')
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable')

    def test_copy_run_start_asks_the_file_name(self):
        self.assertEqual(self.r1.type('show startup-config'), 'startup-config is not present')
        self.r1.type('configure terminal', 'hostname R1', 'end')
        self.assertEqual(self.r1.type('copy running-config startup-config'), '')
        self.assertEqual(self.r1.prompt(), 'Destination filename [startup-config]? ')
        self.assertEqual(self.r1.type(''), 'Building configuration...\n[OK]')
        startup = self.r1.type('show startup-config')
        self.assertIn('\nhostname R1\n', startup)
        self.assertIn('! NVRAM config last updated at 00:00:00 UTC Mon Mar 1 1993', startup)

    def test_reload_offers_to_save_then_boots_from_the_startup_config(self):
        self.r1.type('configure terminal', 'hostname Edge', 'interface g0/0',
                     'ip address 10.0.0.1 255.0.0.0', 'no shutdown', 'end', 'write memory',
                     'configure terminal', 'hostname Other', 'end')
        self.r1.type('reload')
        self.assertEqual(self.r1.prompt(),
                         'System configuration has been modified. Save? [yes/no]: ')
        self.assertEqual(self.r1.type('maybe'), "% Please answer 'yes' or 'no'.")
        self.r1.type('no')
        self.assertEqual(self.r1.prompt(), 'Proceed with reload? [confirm]')
        reply = self.r1.session.execute('')
        self.assertTrue(reply.closed)
        self.assertTrue(reply.text.endswith('\n\n\nPress RETURN to get started!'))
        self.assertIn('%SYS-5-RELOAD: Reload requested by console.', reply.text)
        self.r1.session.start()
        self.assertEqual(self.r1.prompt(), 'Edge>')
        device = self.lab.devices['R1']
        self.assertFalse(device.ports['GigabitEthernet0/0'].shutdown)
        self.assertTrue(device.ports['GigabitEthernet0/1'].shutdown)
        self.r1.type('enable')
        self.assertEqual(self.r1.type('show ip interface brief').splitlines()[1],
                         'GigabitEthernet0/0     10.0.0.1        YES NVRAM  down'
                         '                  down')

    def test_erase_then_reload_gives_the_factory_router(self):
        self.r1.type('configure terminal', 'hostname Edge', 'end', 'write')
        self.r1.type('erase startup-config')
        self.assertEqual(self.r1.prompt(), 'Erasing the nvram filesystem will remove all '
                                           'configuration files! Continue? [confirm]')
        self.assertEqual(self.r1.type(''), '[OK]\nErase of nvram: complete')
        self.assertIn('%SYS-7-NV_BLOCK_INIT: Initialized the geometry of nvram', self.r1.log()[-1])
        self.r1.type('reload', '')
        self.r1.session.start()
        self.assertEqual(self.r1.prompt(), 'Router>')

    def test_copy_start_run_without_startup(self):
        self.assertEqual(self.r1.type('copy startup-config running-config', ''),
                         '%Error opening nvram:/startup-config (No such file or directory)')


class LogTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()
        two_lans(self.lab)
        self.r1 = Console(self.lab, 'R1')
        self.r1.type('enable', 'configure terminal', 'interface g0/2')

    def test_no_shutdown_without_a_cable_says_down(self):
        self.r1.type('no shutdown')
        self.assertEqual(self.r1.log(), ['*Mar  1 00:00:00.000: %LINK-3-UPDOWN: Interface '
                                         'GigabitEthernet0/2, changed state to down'])
        self.r1.type('shutdown')
        self.assertEqual(self.r1.log(), ['*Mar  1 00:00:00.000: %LINK-5-CHANGED: Interface '
                                         'GigabitEthernet0/2, changed state to administratively '
                                         'down'])

    def test_the_line_protocol_follows_a_second_later(self):
        self.lab.add('cisco-2960', 'SW3')
        cable(self.lab, 'R1', 'GigabitEthernet0/2', 'SW3', 'GigabitEthernet0/1')
        self.r1.type('no shutdown')
        self.lab.run(2)
        self.assertEqual(self.r1.log(), [
            '*Mar  1 00:00:00.000: %LINK-3-UPDOWN: Interface GigabitEthernet0/2, changed state '
            'to up',
            '*Mar  1 00:00:01.000: %LINEPROTO-5-UPDOWN: Line protocol on Interface '
            'GigabitEthernet0/2, changed state to up',
        ])

    def test_the_peer_shutting_its_port_brings_the_line_down(self):
        self.lab.devices['SW1'].ports['GigabitEthernet0/1'].shutdown = True
        self.lab.run(2)
        self.assertEqual(self.r1.log(), [
            '*Mar  1 00:00:00.000: %LINK-3-UPDOWN: Interface GigabitEthernet0/0, changed state '
            'to down',
            '*Mar  1 00:00:01.000: %LINEPROTO-5-UPDOWN: Line protocol on Interface '
            'GigabitEthernet0/0, changed state to down',
        ])

    def test_leaving_configuration_mode_is_logged(self):
        self.r1.type('end')
        self.assertEqual(self.r1.log(), ['*Mar  1 00:00:00.000: %SYS-5-CONFIG_I: Configured from '
                                         'console by console'])
