"""What Ubuntu prints (copied from the real programs: tests/fixtures/linux_ubuntu.json) and
what the lab says of what it does not simulate (in French)."""

from __future__ import annotations

LAB = 'Network LABS : '

# ---- iproute2 6.1 ----

IP = {
    'usage': '''Usage: ip [ OPTIONS ] OBJECT { COMMAND | help }
       ip [ -force ] -batch filename
where  OBJECT := { address | addrlabel | amt | fou | help | ila | ioam | l2tp |
                   link | macsec | maddress | monitor | mptcp | mroute | mrule |
                   neighbor | neighbour | netconf | netns | nexthop | ntable |
                   ntbl | route | rule | sr | tap | tcpmetrics |
                   token | tunnel | tuntap | vrf | xfrm }
       OPTIONS := { -V[ersion] | -s[tatistics] | -d[etails] | -r[esolve] |
                    -h[uman-readable] | -iec | -j[son] | -p[retty] |
                    -f[amily] { inet | inet6 | mpls | bridge | link } |
                    -4 | -6 | -M | -B | -0 |
                    -l[oops] { maximum-addr-flush-attempts } | -br[ief] |
                    -o[neline] | -t[imestamp] | -ts[hort] | -b[atch] [filename] |
                    -rc[vbuf] [size] | -n[etns] name | -N[umeric] | -a[ll] |
                    -c[olor]}''',
    'object': 'Object "{word}" is unknown, try "ip help".',
    'option': 'Option "{word}" is unknown, try "ip -help".',
    'command': 'Command "{word}" is unknown, try "ip {object} help".',
    'no-device': 'Device "{name}" does not exist.',
    'cannot-find': 'Cannot find device "{name}"',
    'bad-prefix': 'Error: any valid prefix is expected rather than "{word}".',
    'address-exists': 'Error: ipv4: Address already assigned.',
    'address-not-found': 'Error: ipv4: Address not found.',
    'route-exists': 'RTNETLINK answers: File exists',
    'invalid-gateway': 'Error: Nexthop has invalid gateway.',
    'no-such-route': 'RTNETLINK answers: No such process',
    'not-permitted': 'RTNETLINK answers: Operation not permitted',
    'flush-not-permitted': 'Failed to send flush request: Operation not permitted',
    'unreachable': 'RTNETLINK answers: Network is unreachable',
}

# ---- iputils 20240117 ----

PING_USAGE = 'ping: usage error: Destination address required'
TRACEPATH_USAGE = '''
Usage
  tracepath [options] <destination>

Options:
  -4             use IPv4
  -6             use IPv6
  -b             print both name and IP
  -l <length>    use packet <length>
  -m <hops>      use maximum <hops>
  -n             no reverse DNS name resolution
  -p <port>      use destination <port>
  -V             print version and exit
  <destination>  DNS name or IP address

For more details see tracepath(8).'''
NAME_ERRORS = {  # glibc's getaddrinfo errors, as ping prints them
    'nxdomain': 'Name or service not known',
    'again': 'Temporary failure in name resolution',
}

# ---- sudo 1.9.15 and bash 5.2 (/etc/bash.bashrc) ----

SUDO_HINT = ('To run a command as administrator (user "root"), use "sudo <command>".\n'
             'See "man sudo_root" for details.\n\n')
SUDO_PROMPT = '[sudo] password for {user}: '
SUDO_AGAIN = 'Sorry, try again.'
SUDO_GAVE_UP = 'sudo: 3 incorrect password attempts'
SUDO_NO_PASSWORD = 'sudo: a password is required'  # Ctrl+C at its question
NOT_FOUND = '{word}: command not found'

# command-not-found 23.04, for commands a fresh Ubuntu Server 24.04 does not have (net-tools
# and traceroute are not installed). Suggestions that are as close to the word come in an
# order that changes from one run to the next: this is one of them.
NOT_INSTALLED = {
    'traceroute': '''Command 'traceroute' not found, but can be installed with:
sudo apt install inetutils-traceroute  # version 2:2.5-3ubuntu4.2, or
sudo apt install traceroute            # version 1:2.1.5-1''',
    'ifconfig': '''Command 'ifconfig' not found, but can be installed with:
sudo apt install net-tools''',
    'netstat': '''Command 'netstat' not found, but can be installed with:
sudo apt install net-tools''',
    'route': '''Command 'route' not found, but can be installed with:
sudo apt install net-tools''',
    'arp': '''Command 'arp' not found, but can be installed with:
sudo apt install net-tools''',
    'tracert': '''Command 'tracert' not found, did you mean:
  command 'tracer' from deb pvm-dev (3.4.6-5)
  command 'tracert6' from deb ndisc6 (1.0.4-2ubuntu2)
Try: sudo apt install <deb name>''',
    'ipconfig': '''Command 'ipconfig' not found, did you mean:
  command 'iwconfig' from deb wireless-tools (30~pre9-13.1ubuntu4)
  command 'iconfig' from deb ipmiutil (3.1.9-3)
  command 'ifconfig' from deb net-tools (2.10-0.1ubuntu4.4)
  command 'hipconfig' from deb hipcc (5.2.3-12)
Try: sudo apt install <deb name>''',
}

# ---- the lab's own sentences ----

TEXTS = {
    'shell': "la syntaxe du shell (« {sign} ») n'est pas simulée : une commande par ligne, "
             'avec ses mots, sans tube, redirection, variable ni motif.',
    'path': "les chemins (« {word} ») ne sont pas simulés : tapez le nom de la commande.",
    'not_simulated': "« {word} » existe sur Ubuntu Server mais n'est pas simulé.",
    'arguments': "« {word} » est simulé sans arguments.",
    'similar': "Ubuntu répondrait « Command '{word}' not found, did you mean: » et les "
               'commandes proches de sa base command-not-found (dont {near}), que le lab '
               "n'a pas.",
    'ip_option': "l'option « {word} » d'ip n'est pas simulée (le lab simule -4, -br et -help).",
    'ip_object': "« ip {object} » existe mais n'est pas simulé : le lab simule ip address, "
                 'ip link, ip route et ip neigh.',
    'ip_syntax': "cette forme d'« ip {object} » n'est pas simulée ; le lab simule : {forms}.",
    'one_address': 'le lab simule une seule adresse IPv4 par carte ; supprimez d’abord '
                   '{address}.',
    'kernel_route': "supprimer la route d'une adresse (proto kernel) n'est pas simulé.",
    'lo': "changer lo n'est pas simulé.",
    'host_bits': "un préfixe avec des bits d'hôte ({prefix}) n'est pas simulé.",
    'ping_option': "l'option « {word} » de ping n'est pas simulée (le lab simule -c, -i, -n, "
                   '-q, -s, -t et -W).',
    'tracepath_option': "l'option « {word} » de tracepath n'est pas simulée (le lab simule "
                        '-n et -m).',
    'option_value': "la valeur « {value} » de -{option} n'est pas simulée (le lab prend de "
                    '{low} à {high}).',
    'ping_targets': "plusieurs adresses (un routage par la source) ne sont pas simulées.",
    'names_local': "le nom de la machine (« {name} ») n'est pas simulé : utilisez son "
                   'adresse.',
    'resolve_single': "« {name} » serait demandé par LLMNR, que le lab ne simule pas : "
                      'donnez un nom complet ou une adresse.',
    'dns_name': "« {name} » ne tient pas dans une question DNS (lettres sans accent, 63 "
                "caractères au plus entre deux points) ; ce qu'Ubuntu affiche ici n'est "
                'pas encore vérifié.',
    'no_address': "le serveur DNS ne donne pas d'adresse IPv4 pour « {name} ».",
    'icmp_code': "un message ICMP de code {code} est arrivé ; ce que tracepath en dit n'est "
                 'pas simulé.',
    'sudo_option': "« sudo {word} » n'est pas simulé : le lab simule sudo COMMANDE, sudo -i "
                   'et sudo -k.',
    'hostname_option': "« hostname {word} » n'est pas simulé : le lab simule hostname et "
                       'hostname -I.',
    'hostname_change': "changer le nom ici n'est pas simulé : renommez l'appareil dans le lab.",
}


def lab_line(key: str, **values) -> str:
    return LAB + TEXTS[key].format(**values)
