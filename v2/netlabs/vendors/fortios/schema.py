"""The configuration tables FortiOS has in the lab, their fields, and how values are typed.

Each field has a kind that says how `set` reads it and how `show` writes it back:
- option: one word of a list (enable, accept);
- options: several words of a list (allowaccess ping https ssh);
- string: free text, written between double quotes;
- names: one or more names of other objects, each between double quotes;
- integer: a number in a range;
- ip: an IPv4 address;
- ipmask: an address and its mask (192.168.1.99 255.255.255.0, or 192.168.1.99/24);
- classnet: a subnet, written the same way;
- ports: TCP or UDP destination port ranges (80, 1-65535).
The defaults are those of the FortiOS 7.4.4 CLI Reference (docs.fortinet.com).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
from typing import Any

from ...cli.grammar import is_number


@dataclass(frozen=True)
class Field:
    name: str
    kind: str
    default: Any = None
    choices: tuple[str, ...] = ()
    low: int = 0
    high: int = 4294967295
    length: int = 35  # longest string
    refers: str = ''  # names: what they name ('interface', 'address', 'service')
    hidden: bool = False  # never written by show (an engine detail)


@dataclass(frozen=True)
class Table:
    """config PATH: a table of entries (edit KEY), or one object (SINGLE)."""

    path: str
    fields: tuple[Field, ...]
    key: str = 'name'  # the key's field: written `edit "name"` or `edit 1`
    numbered: bool = False  # the key is a number (policies, static routes)
    single: bool = False
    creatable: bool = True  # whether edit may add entries
    required: tuple[str, ...] = ()  # fields next refuses to leave empty

    def field(self, name: str) -> Field | None:
        return next((f for f in self.fields if f.name == name), None)

    @property
    def scope(self) -> str:
        """The word the prompt shows inside this table: (interface), (policy), (global)."""
        return self.path.split()[-1]


ALLOWACCESS = ('ping', 'https', 'ssh', 'snmp', 'http', 'telnet', 'fgfm', 'radius-acct',
               'probe-response', 'fabric', 'ftm', 'speed-test')
ENABLE = ('enable', 'disable')

INTERFACE = Table('system interface', (
    Field('vdom', 'string', '', length=31),
    Field('mode', 'option', 'static', ('static', 'dhcp', 'pppoe')),
    Field('ip', 'ipmask', None),
    Field('allowaccess', 'options', (), ALLOWACCESS),
    Field('status', 'option', 'up', ('up', 'down')),
    Field('type', 'option', 'vlan', ('physical', 'vlan', 'aggregate', 'redundant', 'tunnel',
                                     'vdom-link', 'loopback', 'switch', 'vap-switch',
                                     'wl-mesh', 'fext-wan', 'vxlan', 'geneve', 'hdlc',
                                     'switch-vlan', 'emac-vlan', 'ssl', 'lan-extension')),
    Field('alias', 'string', '', length=25),
    Field('description', 'string', '', length=255),
    Field('role', 'option', 'undefined', ('lan', 'wan', 'dmz', 'undefined')),
    Field('snmp-index', 'integer', 0, low=0, high=2147483647),
    Field('mtu-override', 'option', 'disable', ENABLE),
    Field('mtu', 'integer', 1500, low=0, high=4294967295),
), creatable=False)

STATIC = Table('router static', (
    Field('status', 'option', 'enable', ENABLE),
    Field('dst', 'classnet', IPv4Network('0.0.0.0/0')),
    Field('gateway', 'ip', IPv4Address(0)),
    Field('blackhole', 'option', 'disable', ENABLE),
    Field('distance', 'integer', 10, low=1, high=255),
    Field('priority', 'integer', 1, low=1, high=65535),
    Field('device', 'names', (), refers='interface', length=35),
    Field('comment', 'string', '', length=255),
), key='seq-num', numbered=True)

ADDRESS = Table('firewall address', (
    Field('type', 'option', 'ipmask', ('ipmask', 'iprange')),
    Field('subnet', 'classnet', IPv4Network('0.0.0.0/0')),
    Field('start-ip', 'ip', IPv4Address(0)),
    Field('end-ip', 'ip', IPv4Address(0)),
    Field('comment', 'string', '', length=255),
))

ADDRGRP = Table('firewall addrgrp', (
    Field('member', 'names', (), refers='address', length=79),
    Field('comment', 'string', '', length=255),
), required=('member',))

SERVICE = Table('firewall service custom', (
    Field('protocol', 'option', 'TCP/UDP/SCTP', ('TCP/UDP/SCTP', 'ICMP', 'IP')),
    Field('tcp-portrange', 'ports', ()),
    Field('udp-portrange', 'ports', ()),
    Field('icmptype', 'integer', None, low=0, high=4294967295),
    Field('icmpcode', 'integer', None, low=0, high=255),
    Field('protocol-number', 'integer', 0, low=0, high=254),
    Field('comment', 'string', '', length=255),
))

SERVICE_GROUP = Table('firewall service group', (
    Field('member', 'names', (), refers='service', length=79),
    Field('comment', 'string', '', length=255),
), required=('member',))

POLICY = Table('firewall policy', (
    Field('name', 'string', '', length=35),
    Field('srcintf', 'names', (), refers='interface', length=79),
    Field('dstintf', 'names', (), refers='interface', length=79),
    Field('srcaddr', 'names', (), refers='address', length=79),
    Field('dstaddr', 'names', (), refers='address', length=79),
    Field('action', 'option', 'deny', ('accept', 'deny', 'ipsec')),
    Field('status', 'option', 'enable', ENABLE),
    Field('schedule', 'names', (), refers='schedule', length=35),
    Field('service', 'names', (), refers='service', length=79),
    Field('logtraffic', 'option', 'utm', ('all', 'utm', 'disable')),
    Field('nat', 'option', 'disable', ENABLE),
    Field('comments', 'string', '', length=1023),
), key='policyid', numbered=True,
    required=('srcintf', 'dstintf', 'srcaddr', 'dstaddr', 'schedule', 'service'))

DNS = Table('system dns', (
    Field('primary', 'ip', IPv4Address(0)),
    Field('secondary', 'ip', IPv4Address(0)),
    Field('timeout', 'integer', 5, low=1, high=10),
    Field('retry', 'integer', 2, low=0, high=5),
), single=True)

GLOBAL = Table('system global', (
    Field('hostname', 'string', '', length=35),
    Field('admintimeout', 'integer', 5, low=1, high=480),
    Field('alias', 'string', '', length=35),
), single=True)

TABLES = {table.path: table for table in (
    INTERFACE, STATIC, ADDRESS, ADDRGRP, SERVICE, SERVICE_GROUP, POLICY, DNS, GLOBAL)}
SCHEDULES = ('always',)  # the schedules the lab has: the predefined one


@dataclass
class Entry:
    """One entry of a table (or the one object): its key and the fields set on it."""

    key: Any
    values: dict = field(default_factory=dict)

    def get(self, table: Table, name: str):
        if name in self.values:
            return self.values[name]
        return table.field(name).default


class BadValue(ValueError):
    """A value `set` cannot take; `missing` names a reference that does not exist."""

    def __init__(self, word: str, missing: bool = False) -> None:
        super().__init__(word)
        self.word = word
        self.missing = missing


def parse(spec: Field, words: list[str], known=None):
    """The value WORDS give field SPEC. KNOWN(kind, name) says whether a name exists."""
    if not words:
        raise BadValue('')
    kind = spec.kind
    if kind == 'option':
        if len(words) != 1 or words[0] not in spec.choices:
            raise BadValue(words[0])
        return words[0]
    if kind == 'options':
        bad = next((word for word in words if word not in spec.choices), None)
        if bad is not None:
            raise BadValue(bad)
        return tuple(dict.fromkeys(words))
    if kind == 'string':
        text = ' '.join(words)
        if len(text) > spec.length:
            raise BadValue(words[0])
        return text
    if kind == 'names':
        for word in words:
            if len(word) > spec.length:
                raise BadValue(word)
            if known is not None and not known(spec.refers, word):
                raise BadValue(word, missing=True)
        return tuple(dict.fromkeys(words))
    if kind == 'integer':
        if len(words) != 1 or not is_number(words[0]):
            raise BadValue(words[0])
        number = int(words[0])
        if not spec.low <= number <= spec.high:
            raise BadValue(words[0])
        return number
    if kind == 'ip':
        return _address(words)
    if kind in ('ipmask', 'classnet'):
        return _with_mask(words, kind == 'classnet')
    if kind == 'ports':
        return tuple(_range(word) for word in words)
    raise BadValue(words[0])


def _address(words: list[str]) -> IPv4Address:
    if len(words) != 1:
        raise BadValue(words[-1])
    try:
        return IPv4Address(words[0])
    except ValueError:
        raise BadValue(words[0]) from None


def _with_mask(words: list[str], network: bool):
    try:
        if len(words) == 1 and '/' in words[0]:
            interface = IPv4Interface(words[0])
        elif len(words) == 2:
            interface = IPv4Interface(f'{words[0]}/{words[1]}')
        else:
            raise BadValue(words[-1])
    except ValueError:
        raise BadValue(words[-1]) from None
    if network:
        return interface.network
    return interface


def _range(word: str) -> tuple[int, int]:
    low, _, high = word.partition('-')
    high = high.partition(':')[0]  # a source range after ':' is not simulated
    if not is_number(low) or (high and not is_number(high)):
        raise BadValue(word)
    first, last = int(low), int(high or low)
    if not 0 <= first <= last <= 65535:
        raise BadValue(word)
    return first, last


def written(spec: Field, value) -> str:
    """VALUE as `show` writes it after `set NAME`."""
    kind = spec.kind
    if kind == 'string':
        return f'"{value}"'
    if kind == 'names':
        return ' '.join(f'"{name}"' for name in value)
    if kind == 'options':
        return ' '.join(value)
    if kind == 'ipmask':
        return f'{value.ip} {value.netmask}'
    if kind == 'classnet':
        return f'{value.network_address} {value.netmask}'
    if kind == 'ports':
        return ' '.join(str(low) if low == high else f'{low}-{high}' for low, high in value)
    return str(value)


def is_default(spec: Field, value) -> bool:
    return value == spec.default or (spec.kind in ('names', 'options', 'ports') and not value)
