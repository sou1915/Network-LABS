"""The Ubuntu server's terminal beyond the capture: bash's history, sudo's shells, what the
lab says where it does not simulate, ip's own options (read on iproute2 6.1's binary)."""

import unittest

from helpers import ip, ping
from linux_fixtures import Bash, server_lab

from netlabs.net.packets import ICMP_UNREACHABLE, PROTO_UDP, UNREACHABLE_PORT, Icmp, Udp
from netlabs.vendors.linux import programs
from netlabs.vendors.linux.ip import option_of
from netlabs.vendors.linux.text import lab_line

PASSWORD = 'ubuntu'


class ShellTest(unittest.TestCase):
    def setUp(self):
        self.lab, self.server, _ = server_lab(reverse=True)
        self.user = Bash(self.lab, 'vm')

    def history(self, bash=None) -> list[str]:
        return [line[7:] for line in (bash or self.user).run('history').splitlines()]

    def test_history_skips_a_line_after_a_space_and_a_repeat(self):
        for line in ('whoami', ' whoami', 'hostname', 'hostname', ' hostname'):
            self.user.run(line)
        self.assertEqual(self.user.run('history'),
                         '    1  whoami\n    2  hostname\n    3  history\n')

    def test_history_c_empties_it(self):
        self.user.run('whoami')
        self.user.run('history -c')
        self.assertEqual(self.history(), ['history'])

    def test_root_shell_has_its_own_history_kept_in_its_file(self):
        self.user.run('whoami')
        self.user.typed('sudo -i', [PASSWORD])
        self.assertEqual(self.user.run('whoami'), 'root\n')
        self.assertEqual(self.history(), ['whoami', 'history'])
        self.assertEqual(self.user.run('exit'), 'logout\n')
        self.assertEqual(self.history(), ['whoami', 'sudo -i', 'history'])
        self.user.run('sudo -i')  # sudo remembers the password: no question
        self.assertEqual(self.history(), ['whoami', 'history', 'exit', 'history'])

    def test_a_new_terminal_reads_what_the_last_one_kept(self):
        self.user.run('hostname')
        self.assertEqual(self.user.session.execute('exit').closed, True)
        other = Bash(self.lab, 'vm', self.user.system)
        self.assertEqual(self.history(other), ['hostname', 'exit', 'history'])

    def test_sudo_runs_sudo_and_its_shell(self):
        self.assertEqual(self.user.typed('sudo sudo whoami', [PASSWORD]),
                         '[sudo] password for ubuntu: \nroot\n')
        self.user.run('sudo sudo -i')
        self.assertEqual(self.user.session.prompt(), 'root@vm:~# ')
        self.assertEqual(self.user.run('sudo history'), 'sudo: history: command not found\n')

    def test_the_hint_goes_once_a_sudo_worked(self):
        self.assertIn('sudo <command>', self.user.greeting)
        self.user.typed('sudo whoami', [PASSWORD])
        self.assertEqual(Bash(self.lab, 'vm', self.user.system).greeting, '')

    def test_shell_syntax_is_not_simulated(self):
        self.assertTrue(self.user.run('ip a | grep inet').startswith(
            'Network LABS : la syntaxe du shell (« | »)'))

    def test_names_come_back_when_the_server_has_them(self):
        ping(self.lab, self.lab.devices['R1'], '10.2.2.10', count=1)  # IOS's ARP first
        text = self.user.run('ping -c 1 pc2.lab.test')
        self.assertIn('64 bytes from pc2.lab.test (10.2.2.10): icmp_seq=1 ttl=63', text)
        self.assertEqual(self.user.run('tracepath nosuch.lab.test'),
                         'tracepath: nosuch.lab.test: Name or service not known\n')


    def test_a_name_dns_cannot_carry(self):
        for name in ('شو.com', 'é.com', 'x' * 64 + '.com', 'a..b'):
            for command in ('ping -c 1', 'tracepath'):
                self.assertEqual(self.user.run(f'{command} {name}'),
                                 lab_line('dns_name', name=name) + '\n')


class OwnPacketTest(unittest.TestCase):
    """A datagram to a closed port of the server itself is answered at once, from where it
    went (tracepath to 127.0.0.1 and to its own address, in the capture)."""

    def test_port_unreachable_stays_on_the_server(self):
        lab, server, _ = server_lab()
        heard = []
        server.stack.listeners.append(lambda packet: heard.append(packet) and False)
        for address in ('127.0.0.1', '192.168.1.10'):
            server.stack.send(ip(address), PROTO_UDP, Udp(33000, 44444, 0))
        lab.run(1)
        errors = [(str(packet.src), str(packet.dst)) for packet in heard
                  if isinstance(packet.payload, Icmp) and packet.payload.type == ICMP_UNREACHABLE
                  and packet.payload.code == UNREACHABLE_PORT]
        self.assertEqual(errors, [('127.0.0.1', '127.0.0.1'), ('192.168.1.10', '192.168.1.10')])


class CommandNotFoundTest(unittest.TestCase):
    def test_a_word_one_letter_from_a_command(self):
        self.assertEqual(programs.similar('pnig'), ['ping'])
        self.assertEqual(programs.similar('tracpath'), ['tracepath'])
        self.assertEqual(programs.similar('whoam'), ['whoami'])
        self.assertEqual(programs.similar('lss'), ['less', 'ls', 'ss'])

    def test_no_suggestion_for_a_short_word_nor_a_command_not_in_the_database(self):
        self.assertEqual(programs.similar('pn'), [])  # under 3 letters
        self.assertEqual(programs.similar('ipconfi'), [])  # ipconfig is not a command
        self.assertEqual(programs.similar('exi'), [])  # exit is bash's
        self.assertEqual(programs.similar('xyzzy'), [])

    def test_the_lab_says_what_ubuntu_would_offer(self):
        lab, _, _ = server_lab()
        text = Bash(lab, 'vm').run('pnig')
        self.assertTrue(text.startswith("Network LABS : Ubuntu répondrait « Command 'pnig' "
                                        'not found, did you mean: »'))
        self.assertIn('« ping »', text)


class IpOptionTest(unittest.TestCase):
    def test_options_as_iproute2_matches_them(self):
        # read on the real binary: `ip WORD help` says "Option ... is unknown" or not
        known = {'-s': '-stats', '-d': '-details', '-j': '-json', '-br': '-brief',
                 '-b': '-batch', '-h': '-human', '-he': '-help', '-c': '-color',
                 '-color=never': '-color', '-c=': '-color', '-n': '-netns', '-a': '-all',
                 '-o': '-oneline', '-t': '-timestamp', '-ts': '-tshort', '-f': '-family',
                 '-r': '-resolve', '-0': '-0', '-V': '-Version', '-i': '-iec',
                 '-echo': '-echo', '-p': '-pretty', '-N': '-Numeric', '-rc': '-rcvbuf',
                 '-l': '-loops', '-': '-loops', '-4': '-4', '-human-r': '-human-readable'}
        for word, option in known.items():
            self.assertEqual(option_of(word), option, word)
        for word in ('-x', '-q', '-e', '-T', '-z', '-c=bad', '-44', '-4x', '-brieff'):
            self.assertIsNone(option_of(word), word)

    def test_unknown_and_unsimulated_options(self):
        lab, _, _ = server_lab()
        user = Bash(lab, 'vm')
        self.assertEqual(user.run('ip -x a'), 'Option "-x" is unknown, try "ip -help".\n')
        self.assertEqual(user.run('ip --x a'), 'Option "-x" is unknown, try "ip -help".\n')
        self.assertTrue(user.run('ip -s a').startswith("Network LABS : l'option « -s »"))
        self.assertTrue(user.run('ip -help').startswith('Usage: ip [ OPTIONS ] OBJECT'))


if __name__ == '__main__':
    unittest.main()
