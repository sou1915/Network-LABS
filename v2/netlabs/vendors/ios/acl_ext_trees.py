"""Extended IP access lists (100-199 and 2000-2699) as `?` lists them, built in code.

An entry reads: protocol, source, [source ports], destination, [destination ports or ICMP
message], [options]. Written as text, every way to type the source would repeat all that
follows it; here the nodes that follow are shared instead (see cli/grammar.py). Help texts
are IOS's own; docs/FIDELITY.md gives the sources and the ones not yet checked.
"""

from __future__ import annotations

from ...cli.grammar import MORE, Node
from .acl_names import ICMP_MESSAGES, PROTOCOLS, UDP_PORTS, XE_PROTOCOLS, tcp_ports

ENTRY = 'access_list_extended'
LISTS = (('<100-199>', 'IP extended access list'),
         ('<2000-2699>', 'IP extended access list (expanded range)'))
OPTIONS = (  # what may end an entry; the lab simulates none of it
    ('dscp', 'Match packets with given dscp value'),
    ('fragments', 'Check non-initial fragments'),
    ('log', 'Log matches against this entry'),
    ('log-input', 'Log matches against this entry, including input interface'),
    ('precedence', 'Match packets with given precedence value'),
    ('time-range', 'Specify a time-range'),
    ('tos', 'Match packets with given TOS value'),
)
OPERATORS = (('eq', 'Match only packets on a given port number'),
             ('gt', 'Match only packets with a greater port number'),
             ('lt', 'Match only packets with a lower port number'),
             ('neq', 'Match only packets not on a given port number'),
             ('range', 'Match only packets in the range of port numbers'))


def _unsimulated(token: str, text: str = '', action: str = 'not_simulated') -> Node:
    """A word the lab does not simulate, and whatever follows it (in a `no access-list`,
    ACTION: the whole list goes all the same)."""
    return Node(token, text, action=action, children=[Node(MORE, action=action)])


def _more(action: str) -> str:
    return 'not_simulated' if action == ENTRY else action


def _ports(side: str, names, after: list[Node], action: str | None) -> list[Node]:
    """eq, gt, lt, neq and range, each followed by a port (two for range), then AFTER."""
    def values(name: str, children: list[Node], end: str | None) -> list[Node]:
        return [Node('<0-65535>', 'Port number', name, end, children)] + [
            Node(word, text, name, end, children) for word, text, _ in names]
    single = values(f'{side}port', after, action)
    low = values(f'{side}port', values(f'{side}port_high', after, action), None)
    return [Node(word, text, f'{side}op', None, low if word == 'range' else single)
            for word, text in OPERATORS]


def _side(side: str, after: list[Node], action: str | None) -> list[Node]:
    """An address and its wildcard, `any` or `host` and an address, then AFTER."""
    name = 'Source' if side == 's' else 'Destination'
    key = 'src' if side == 's' else 'dst'
    return [
        Node('A.B.C.D', f'{name} address', key, None,
             [Node('A.B.C.D', f'{name} wildcard bits', f'{key}_wild', action, after)]),
        Node('any', f'Any {name.lower()} host', f'{key}_any', action, after),
        Node('host', f'A single {name.lower()} host', None, None,
             [Node('HOST', f'{name} address', f'{key}_host', action, after)]),
    ]


def _entry(protocol: str, action: str, xe: bool) -> list[Node]:
    """What follows the protocol: the source and the rest."""
    options = [_unsimulated(word, text, _more(action)) for word, text in OPTIONS]
    if protocol in ('tcp', 'udp'):
        names = tcp_ports(xe) if protocol == 'tcp' else UDP_PORTS
        end = list(options)
        if protocol == 'tcp':
            end += [Node('established', 'Match established connections', 'established',
                         action, options), Node(MORE, action=_more(action))]
        destination = _side('d', _ports('d', names, end, action) + end, action)
        return _side('s', _ports('s', names, destination, None) + destination, None)
    if protocol == 'icmp':
        code = [Node('<0-255>', 'ICMP message code', 'icmp_code', action, options)]
        end = [Node('<0-255>', 'ICMP message type', 'icmp_type', action, code + options)]
        end += [Node(word, text, 'icmp_name', action, options)
                for word, text, _, _ in ICMP_MESSAGES]
        end += options + [Node(MORE, action=_more(action))]
        return _side('s', _side('d', end, action), None)
    return _side('s', _side('d', options, action), None)


def _protocols(action: str, xe: bool) -> list[Node]:
    plain = _entry('ip', action, xe)
    nodes = [Node('<0-255>', 'An IP protocol number', 'protocol', None, plain)]
    for word, text, _ in PROTOCOLS:
        follows = _entry(word, action, xe) if word in ('tcp', 'udp', 'icmp') else plain
        nodes.append(Node(word, text, 'protocol', None, follows))
    if xe:
        nodes += [_unsimulated(word, text, _more(action)) for word, text in XE_PROTOCOLS]
    return nodes


def _list(action: str, remark: str, xe: bool) -> list[Node]:
    """The children of `access-list 100`, or of `no access-list 100` (ACTION no_access_list:
    whatever entry is typed after it, the whole list goes, as on a real router)."""
    protocols = _protocols(action, xe)
    return [
        Node('deny', 'Specify packets to reject', 'verb', None, protocols),
        _unsimulated('dynamic', 'Specify a DYNAMIC list of PERMITs or DENYs', _more(action)),
        Node('permit', 'Specify packets to forward', 'verb', None, protocols),
        Node('remark', 'Access list entry comment', children=[
            Node('LINE', 'Comment up to 100 characters', 'text', remark)]),
    ]


def graft(config: Node, xe: bool) -> None:
    """Put the extended lists under `access-list` and `no access-list` of the config tree."""
    entry = _list(ENTRY, 'access_list_remark', xe)
    negated = _list('no_access_list', 'not_simulated', xe)
    for parent, children, action in ((config.child('access-list'), entry, None),
                                     (config.child('no').child('access-list'), negated,
                                      'no_access_list')):
        for token, text in LISTS:
            parent.children.append(Node(token, text, 'number', action, children))
