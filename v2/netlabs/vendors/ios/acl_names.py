"""The names an extended access list takes for protocols, UDP and TCP ports and ICMP
messages, with the help text `?` shows beside each one and the number it stands for.

IOS writes a protocol or a port by its name when it has one (« eq 80 » is shown as
« eq www », « eq 22 » stays « eq 22 »). docs/FIDELITY.md gives the sources: real routers'
`?` and the tables of a Cisco ACL interpreter copied from them.
"""

from __future__ import annotations

# `access-list 101 permit ?` on IOS 15: (keyword, help, protocol number; None for `ip`)
PROTOCOLS = (
    ('ahp', 'Authentication Header Protocol', 51),
    ('eigrp', "Cisco's EIGRP routing protocol", 88),
    ('esp', 'Encapsulation Security Payload', 50),
    ('gre', "Cisco's GRE tunneling", 47),
    ('icmp', 'Internet Control Message Protocol', 1),
    ('igmp', 'Internet Gateway Message Protocol', 2),
    ('ip', 'Any Internet Protocol', None),
    ('ipinip', 'IP in IP tunneling', 94),
    ('nos', 'KA9Q NOS compatible IP over IP tunneling', 4),
    ('ospf', 'OSPF routing protocol', 89),
    ('pcp', 'Payload Compression Protocol', 108),
    ('pim', 'Protocol Independent Multicast', 103),
    ('tcp', 'Transmission Control Protocol', 6),
    ('udp', 'User Datagram Protocol', 17),
)
# What IOS XE adds to that list, and the lab does not simulate.
XE_PROTOCOLS = (('dvmrp', 'dvmrp'), ('object-group', 'Service object group'))

# `eq ?` after tcp on IOS 15: (keyword, help, port)
TCP_PORTS = (
    ('bgp', 'Border Gateway Protocol (179)', 179), ('chargen', 'Character generator (19)', 19),
    ('cmd', 'Remote commands (rcmd, 514)', 514), ('daytime', 'Daytime (13)', 13),
    ('discard', 'Discard (9)', 9), ('domain', 'Domain Name Service (53)', 53),
    ('drip', 'Dynamic Routing Information Protocol (3949)', 3949), ('echo', 'Echo (7)', 7),
    ('exec', 'Exec (rsh, 512)', 512), ('finger', 'Finger (79)', 79),
    ('ftp', 'File Transfer Protocol (21)', 21), ('ftp-data', 'FTP data connections (20)', 20),
    ('gopher', 'Gopher (70)', 70), ('hostname', 'NIC hostname server (101)', 101),
    ('ident', 'Ident Protocol (113)', 113), ('irc', 'Internet Relay Chat (194)', 194),
    ('klogin', 'Kerberos login (543)', 543), ('kshell', 'Kerberos shell (544)', 544),
    ('login', 'Login (rlogin, 513)', 513), ('lpd', 'Printer service (515)', 515),
    ('nntp', 'Network News Transport Protocol (119)', 119),
    ('pim-auto-rp', 'PIM Auto-RP (496)', 496),
    ('pop2', 'Post Office Protocol v2 (109)', 109), ('pop3', 'Post Office Protocol v3 (110)', 110),
    ('smtp', 'Simple Mail Transport Protocol (25)', 25),
    ('sunrpc', 'Sun Remote Procedure Call (111)', 111),
    ('tacacs', 'TAC Access Control System (49)', 49),
    ('talk', 'Talk (517)', 517), ('telnet', 'Telnet (23)', 23), ('time', 'Time (37)', 37),
    ('uucp', 'Unix-to-Unix Copy Program (540)', 540), ('whois', 'Nicname (43)', 43),
    ('www', 'World Wide Web (HTTP, 80)', 80),
)
# The same list on IOS XE: without drip, with four more names.
XE_TCP_PORTS = tuple(port for port in TCP_PORTS if port[0] != 'drip') + (
    ('msrpc', 'MS Remote Procedure Call (135)', 135),
    ('onep-plain', 'Onep Cleartext (15001)', 15001),
    ('onep-tls', 'Onep TLS (15002)', 15002), ('syslog', 'Syslog (514)', 514),
)
UDP_PORTS = (
    ('biff', 'Biff (mail notification, comsat, 512)', 512),
    ('bootpc', 'Bootstrap Protocol (BOOTP) client (68)', 68),
    ('bootps', 'Bootstrap Protocol (BOOTP) server (67)', 67), ('discard', 'Discard (9)', 9),
    ('dnsix', 'DNSIX security protocol auditing (195)', 195),
    ('domain', 'Domain Name Service (DNS, 53)', 53), ('echo', 'Echo (7)', 7),
    ('isakmp', 'Internet Security Association and Key Management Protocol (500)', 500),
    ('mobile-ip', 'Mobile IP registration (434)', 434),
    ('nameserver', 'IEN116 name service (obsolete, 42)', 42),
    ('netbios-dgm', 'NetBios datagram service (138)', 138),
    ('netbios-ns', 'NetBios name service (137)', 137),
    ('netbios-ss', 'NetBios session service (139)', 139),
    ('non500-isakmp', 'Internet Security Association and Key Management Protocol (4500)', 4500),
    ('ntp', 'Network Time Protocol (123)', 123), ('pim-auto-rp', 'PIM Auto-RP (496)', 496),
    ('rip', 'Routing Information Protocol (router, in.routed, 520)', 520),
    ('snmp', 'Simple Network Management Protocol (161)', 161),
    ('snmptrap', 'SNMP Traps (162)', 162),
    ('sunrpc', 'Sun Remote Procedure Call (111)', 111), ('syslog', 'System Logger (514)', 514),
    ('tacacs', 'TAC Access Control System (49)', 49), ('talk', 'Talk (517)', 517),
    ('tftp', 'Trivial File Transfer Protocol (69)', 69), ('time', 'Time (37)', 37),
    ('who', 'Who service (rwho, 513)', 513),
    ('xdmcp', 'X Display Manager Control Protocol (177)', 177),
)

# ICMP messages by name: (keyword, help, type, code; None: any code). A real router knows
# many more; `?` says so.
ICMP_MESSAGES = (
    ('echo', 'Echo (ping)', 8, None),
    ('echo-reply', 'Echo reply', 0, None),
    ('host-unreachable', 'Host unreachable', 3, 1),
    ('net-unreachable', 'Net unreachable', 3, 0),
    ('port-unreachable', 'Port unreachable', 3, 3),
    ('protocol-unreachable', 'Protocol unreachable', 3, 2),
    ('ttl-exceeded', 'TTL exceeded', 11, 0),
    ('unreachable', 'All unreachables', 3, None),
)


def tcp_ports(xe: bool) -> tuple:
    return XE_TCP_PORTS if xe else TCP_PORTS


def port_number(word, protocol: int, xe: bool = False) -> int:
    """A port typed as a number or by its name."""
    if isinstance(word, int):
        return word
    table = tcp_ports(xe) if protocol == 6 else UDP_PORTS
    return next(port for name, _, port in table if name == word)


def port_word(port: int, protocol: int, xe: bool = False) -> str:
    """How IOS writes PORT: its name when it has one."""
    table = tcp_ports(xe) if protocol == 6 else UDP_PORTS
    return next((name for name, _, number in table if number == port), str(port))


def protocol_number(word) -> int | None:
    """None for `ip` (every protocol)."""
    if isinstance(word, int):
        return word
    return next(number for name, _, number in PROTOCOLS if name == word)


def protocol_word(number: int | None) -> str:
    if number is None:
        return 'ip'
    return next((name for name, _, value in PROTOCOLS if value == number), str(number))


def icmp_message(name: str) -> tuple[int, int | None]:
    return next((kind, code) for word, _, kind, code in ICMP_MESSAGES if word == name)
