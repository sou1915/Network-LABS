"""The FortiGate's configuration: its tables as FortiOS keeps them, and what they make the
device do once an entry is saved (`next` or `end`)."""

from __future__ import annotations

from ipaddress import IPv4Network

from ...devices import firewall as fw
from ...devices.fortigate import StaticEntry
from .schema import ADDRESS, INTERFACE, POLICY, SCHEDULES, SERVICE, TABLES, Entry, Table
from .text import lab_line


class Refused(ValueError):
    """An entry `next` will not save: LINES say why."""

    def __init__(self, lines: list[str]) -> None:
        super().__init__(lines[0] if lines else '')
        self.lines = lines


class Cmdb:
    """Every table's entries, in their order, and the single objects."""

    def __init__(self, device) -> None:
        self.device = device
        self.tables: dict[str, dict] = {}
        self.singles: dict[str, Entry] = {}
        self.reset()

    def reset(self) -> None:
        """The configuration a FortiGate-VM leaves the factory with, as far as the lab has
        it: its ports, the addresses all and none, the predefined services."""
        self.tables = {path: {} for path, table in TABLES.items() if not table.single}
        self.singles = {path: Entry(None) for path, table in TABLES.items() if table.single}
        for number, name in enumerate(self.device.ports, 1):
            self.tables[INTERFACE.path][name] = Entry(name, {
                'vdom': 'root', 'type': 'physical', 'snmp-index': number})
        addresses = self.tables[ADDRESS.path]
        addresses['all'] = Entry('all')
        addresses['none'] = Entry('none', {'subnet': IPv4Network('0.0.0.0/32')})
        for service in fw.default_services().values():
            self.tables[SERVICE.path][service.name] = Entry(service.name, _service(service))
        self.singles['system global'].values['hostname'] = self.device.model.hostname
        self.apply()

    # ---- names ----

    def known(self, kind: str, name: str, path: str = '') -> bool:
        """Whether NAME is an object of KIND that a field of table PATH may name."""
        if kind == 'interface':
            return name in self.tables[INTERFACE.path] or (name == fw.ANY and path == POLICY.path)
        if kind == 'address':
            return name in self.tables[ADDRESS.path] or name in self.tables['firewall addrgrp']
        if kind == 'service':
            return name in self.tables[SERVICE.path] or \
                name in self.tables['firewall service group']
        if kind == 'schedule':
            return name in SCHEDULES
        return False

    def free_number(self, table: Table) -> int:
        """The number `edit 0` gives a new entry once it is saved."""
        return max((key for key in self.tables[table.path]), default=0) + 1

    # ---- saving ----

    def save(self, table: Table, entry: Entry, original_key=None) -> Entry:
        """Save ENTRY in TABLE (in place of ORIGINAL_KEY, an entry being edited): checked,
        then applied. Raises Refused."""
        if table.single:
            self.singles[table.path] = entry
            self.apply()
            return entry
        missing = next((name for name in table.required if not entry.get(table, name)), None)
        if missing is not None:
            raise Refused([f"Attribute '{missing}' MUST be set.",
                           'Command fail. Return code -56'])
        if table is INTERFACE:
            self._check_address(entry)
        rows = self.tables[table.path]
        if table.numbered and entry.key == 0:
            entry.key = self.free_number(table)
        if original_key in rows and original_key != entry.key:
            del rows[original_key]
        rows[entry.key] = entry
        self.apply()
        return entry

    def _check_address(self, entry: Entry) -> None:
        address = entry.get(INTERFACE, 'ip')
        if address is None or not int(address.ip):
            return
        for name, other in self.tables[INTERFACE.path].items():
            theirs = other.get(INTERFACE, 'ip')
            if name != entry.key and theirs is not None and int(theirs.ip) \
                    and theirs.network.overlaps(address.network):
                raise Refused([lab_line('overlap', name=name)])

    def delete(self, table: Table, key) -> bool:
        rows = self.tables[table.path]
        if key not in rows:
            return False
        del rows[key]
        self.apply()
        return True

    def used(self, kind: str, name: str) -> bool:
        """Whether a policy, group or route names NAME (FortiOS will not delete it then)."""
        for path, rows in self.tables.items():
            table = TABLES[path]
            for spec in table.fields:
                if spec.kind != 'names' or spec.refers != kind:
                    continue
                if any(name in entry.get(table, spec.name) for entry in rows.values()):
                    return True
        return False

    # ---- what the configuration makes the device do ----

    def apply(self) -> None:
        device = self.device
        for name, entry in self.tables[INTERFACE.path].items():
            address = entry.get(INTERFACE, 'ip')
            wanted = address if address is not None and int(address.ip) else None
            if device.interface(name).address != wanted:
                device.set_address(name, wanted)
            status = entry.get(INTERFACE, 'status')
            if device.status[name] != status:
                device.set_status(name, status)
            device.firewall.allowaccess[name] = set(entry.get(INTERFACE, 'allowaccess'))
        static = TABLES['router static']
        device.set_routes([_route(static, entry) for entry in
                           self.tables[static.path].values()])
        self._objects()
        dns = self.singles['system dns']
        servers = [dns.get(TABLES['system dns'], key) for key in ('primary', 'secondary')]
        device.dns = [server for server in servers if int(server)]
        hostname = self.singles['system global'].get(TABLES['system global'], 'hostname')
        device.hostname = hostname or device.model.hostname

    def _objects(self) -> None:
        objects = self.device.firewall.objects
        objects.addresses = {key: _address(entry) for key, entry in
                             self.tables[ADDRESS.path].items()}
        group = TABLES['firewall addrgrp']
        objects.address_groups = {key: fw.AddressGroup(key, list(entry.get(group, 'member')))
                                  for key, entry in self.tables[group.path].items()}
        objects.services = {key: _custom(entry) for key, entry in
                            self.tables[SERVICE.path].items()}
        group = TABLES['firewall service group']
        objects.service_groups = {key: fw.ServiceGroup(key, list(entry.get(group, 'member')))
                                  for key, entry in self.tables[group.path].items()}
        hits = {policy.policyid: policy.hits for policy in objects.policies}
        objects.policies = [_policy(entry, hits.get(entry.key, 0))
                            for entry in self.tables[POLICY.path].values()]


def _route(table: Table, entry: Entry) -> StaticEntry:
    device = entry.get(table, 'device')
    return StaticEntry(entry.key, entry.get(table, 'dst'), entry.get(table, 'gateway'),
                       device[0] if device else '', entry.get(table, 'distance'),
                       entry.get(table, 'priority'), entry.get(table, 'status'),
                       entry.get(table, 'blackhole') == 'enable')


def _address(entry: Entry) -> fw.Address:
    return fw.Address(entry.key, entry.get(ADDRESS, 'type'), entry.get(ADDRESS, 'subnet'),
                      entry.get(ADDRESS, 'start-ip'), entry.get(ADDRESS, 'end-ip'))


def _service(service: fw.Service) -> dict:
    """The fields a predefined service has, as config firewall service custom shows them."""
    values: dict = {}
    if service.protocol != 'TCP/UDP/SCTP':
        values['protocol'] = service.protocol
    if service.tcp:
        values['tcp-portrange'] = tuple(service.tcp)
    if service.udp:
        values['udp-portrange'] = tuple(service.udp)
    if service.icmptype is not None:
        values['icmptype'] = service.icmptype
    return values


def _custom(entry: Entry) -> fw.Service:
    get = entry.get
    return fw.Service(entry.key, get(SERVICE, 'protocol'), list(get(SERVICE, 'tcp-portrange')),
                      list(get(SERVICE, 'udp-portrange')), get(SERVICE, 'icmptype'),
                      get(SERVICE, 'icmpcode'), get(SERVICE, 'protocol-number'))


def _policy(entry: Entry, hits: int) -> fw.Policy:
    get = entry.get
    names = {name: list(get(POLICY, name)) for name in
             ('srcintf', 'dstintf', 'srcaddr', 'dstaddr', 'service')}
    schedule = get(POLICY, 'schedule')
    return fw.Policy(entry.key, get(POLICY, 'name'), schedule=schedule[0] if schedule else '',
                     action=get(POLICY, 'action'), status=get(POLICY, 'status'),
                     nat=get(POLICY, 'nat') == 'enable', hits=hits, **names)
