"""A project: a lab, the system each device runs, and the .netlab file that keeps them.

The file is JSON. It keeps what a real device keeps (an IOS device's running-config and
startup-config, a switch's VLANs, a PC's network settings, an Ubuntu server's netplan
settings, its user and their shell histories), the MAC addresses of each device, where it
sits on the canvas, and the cables. Opening a project boots each IOS device on its saved
running-config, so the CLI checks every line again; an Ubuntu server starts from netplan,
so what `ip` changed is gone, as after a reboot.
"""

from __future__ import annotations

import json
import os
from ipaddress import IPv4Address, IPv4Interface

from .devices.host import AddressError
from .lab import Lab, LabError, rename_key
from .net.mac import Mac
from .vendors.fortios.system import FortiosSystem
from .vendors.ios.running import config_text
from .vendors.ios.system import IosSystem
from .vendors.linux.system import LinuxSystem
from .vendors.windows.system import LANGUAGES, WindowsSystem

FORMAT = 'network-labs-2'
VERSION = 5  # 2: a PC can obtain its address by DHCP; 3: the Internet node;
# 4: the FortiGate; 5: the Ubuntu server
SUFFIX = '.netlab'


class ProjectError(ValueError):
    """A file that cannot be opened as a project; `code` says why (the interface words it,
    see netlabs/ui/text.py)."""

    def __init__(self, code: str, **data) -> None:
        super().__init__(code)
        self.code = code
        self.data = data


class NoSystem:
    """What a device without a system to type into has (the Internet node)."""

    def close(self) -> None:
        pass


class Project:
    """A lab and the system each of its devices runs (IOS, Windows, or none)."""

    def __init__(self) -> None:
        self.lab = Lab()
        self.systems: dict[str, object] = {}
        self.notes = ''  # what the lab is for: the exercise, in the teacher's words
        self.refused: list[tuple[str, str]] = []  # (device, line) IOS refused on opening

    @property
    def devices(self) -> dict:
        return self.lab.devices

    def add(self, model_id: str, name: str | None = None, position=(0, 0),
            language: str = 'fr', macs: list[Mac] | None = None):
        """A new device and its system; LANGUAGE is a PC's Windows language."""
        device = self.lab.add(model_id, name, position, macs)
        if device.model.system == 'ios':
            system = IosSystem(device)
        elif device.model.system == 'windows':
            system = WindowsSystem(device, language)
        elif device.model.system == 'fortios':
            system = FortiosSystem(device)
        elif device.model.system == 'linux':
            system = LinuxSystem(device)
        else:
            system = NoSystem()
        self.systems[device.name] = system
        return device

    def remove(self, name: str) -> None:
        self.systems.pop(name).close()
        self.lab.remove(name)

    def rename(self, old: str, new: str) -> None:
        self.lab.rename(old, new)
        new = new.strip()
        rename_key(self.systems, old, new)
        device = self.lab.devices[new]
        if device.kind == 'pc':
            device.hostname = new  # a PC's name in the lab is its computer's (host) name

    # ---- writing ----

    def to_dict(self) -> dict:
        devices = [self._device(device) for device in self.lab.devices.values()]
        links = [[link.a.device.name, link.a.name, link.b.device.name, link.b.name]
                 for link in self.lab.links]
        return {'format': FORMAT, 'version': VERSION, 'notes': self.notes.splitlines(),
                'devices': devices, 'links': links}

    def _device(self, device) -> dict:
        x, y = self.lab.positions[device.name]
        data = {'name': device.name, 'model': device.model.id, 'x': x, 'y': y,
                'macs': [str(mac) for mac in device.macs()]}
        system = self.systems[device.name]
        if isinstance(system, IosSystem):
            data['ios'] = {
                'running': config_text(system).splitlines(),
                'startup': system.startup.splitlines() if system.startup else None,
                'saved_at': system.saved_at,
                'modified': system.dirty,
                'methods': dict(system.settings.methods),
            }
        if isinstance(system, FortiosSystem):  # FortiOS saves each change as it is made
            data['fortios'] = {'config': system.config_lines(), 'password': system.password}
        if device.kind == 'switch':
            data['vlans'] = {str(vlan): name for vlan, name in sorted(device.vlans.items())}
        if device.kind == 'internet':
            data['internet'] = {'address': str(device.address)}
        if isinstance(system, LinuxSystem):
            data['linux'] = _linux(device, system)
        if isinstance(system, WindowsSystem):
            automatic = device.dhcp.enabled  # its settings come again from DHCP when it opens
            data['windows'] = {
                'language': system.language,
                'dhcp': automatic,
                'address': None if automatic else _text(device.address),
                'gateway': None if automatic else _text(device.gateway),
                'dns': None if automatic else _text(device.dns),
            }
        return data

    def save(self, path: str) -> None:
        """Write the project to PATH (a whole new file, then it replaces the old one)."""
        text = json.dumps(self.to_dict(), indent=1, ensure_ascii=False)
        temporary = path + '.tmp'
        with open(temporary, 'w', encoding='utf-8', newline='\n') as file:
            file.write(text + '\n')
        os.replace(temporary, path)


def _text(value) -> str | None:
    return None if value is None else str(value)


def _linux(device, system: LinuxSystem) -> dict:
    """What the server keeps on its disk: netplan's settings, its user (the password's
    SHA-256), ~/.sudo_as_admin_successful, each user's ~/.bash_history."""
    plan = device.netplan
    return {
        'dhcp': plan.dhcp,
        'address': _text(plan.address),
        'gateway': _text(plan.gateway),
        'dns': _text(plan.dns[0]) if plan.dns else None,
        'user': system.user,
        'password': system.password,
        'admin_successful': system.admin_successful,
        'history': dict(system.history_files),
    }


# ---- reading ----

def load(path: str) -> Project:
    """The project in file PATH; raises ProjectError with what is wrong."""
    try:
        with open(path, encoding='utf-8') as file:
            text = file.read()
    except OSError:
        raise ProjectError('unreadable', path=path) from None
    except UnicodeDecodeError:
        raise ProjectError('not-a-project') from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ProjectError('bad-json', line=error.lineno) from None
    return from_dict(data)


def from_dict(data) -> Project:
    if not isinstance(data, dict) or data.get('format') != FORMAT:
        raise ProjectError('not-a-project')
    version = data.get('version')
    if not isinstance(version, int) or version < 1:
        raise ProjectError('not-a-project')
    if version > VERSION:
        raise ProjectError('too-new', version=version)
    project = Project()
    notes = _list(data, 'notes')
    project.notes = '\n'.join(line for line in notes if isinstance(line, str))
    devices = _list(data, 'devices')
    for number, entry in enumerate(devices, 1):
        _add_device(project, number, entry)
    for number, entry in enumerate(_list(data, 'links'), 1):
        _plug(project, number, entry)
    for number, entry in enumerate(devices, 1):
        if 'ios' in entry:
            _boot(project, entry)
        if 'fortios' in entry:
            _boot_fortios(project, entry)
    return project


def _list(data: dict, key: str) -> list:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise ProjectError('bad-field', field=key)
    return value


def _field(entry, number: int, key: str, kind):
    value = entry.get(key) if isinstance(entry, dict) else None
    if not isinstance(value, kind) or isinstance(value, bool):
        raise ProjectError('bad-device', number=number, field=key)
    return value


def _add_device(project: Project, number: int, entry) -> None:
    name = _field(entry, number, 'name', str)
    if not name.strip():
        raise ProjectError('bad-device', number=number, field='name')
    model = _field(entry, number, 'model', str)
    x = _field(entry, number, 'x', (int, float))
    y = _field(entry, number, 'y', (int, float))
    try:
        macs = [Mac.parse(text) for text in _field(entry, number, 'macs', list)]
    except (ValueError, AttributeError):
        raise ProjectError('bad-macs', name=name) from None
    windows = entry.get('windows') or {}
    if not isinstance(windows, dict):
        raise ProjectError('bad-windows', name=name)
    language = windows.get('language', 'fr')
    if language not in LANGUAGES:
        raise ProjectError('bad-language', name=name, language=language)
    try:
        device = project.add(model, name, (x, y), language, macs)
    except LabError as error:
        raise ProjectError(error.code, **error.data) from None
    if device.kind == 'switch':
        _vlans(device, entry.get('vlans', {}))
    if entry.get('linux') is not None:
        _configure_linux(device, project.systems[name], entry['linux'])
    elif device.kind == 'pc':
        _configure_pc(device, windows)
    if device.kind == 'internet':
        _configure_internet(device, entry.get('internet') or {})


def _vlans(device, vlans) -> None:
    if not isinstance(vlans, dict):
        raise ProjectError('bad-vlans', name=device.name)
    for key, vlan_name in vlans.items():
        try:
            if int(key) != 1:
                device.add_vlan(int(key), str(vlan_name))
        except ValueError:
            raise ProjectError('bad-vlans', name=device.name) from None


def _configure_pc(device, windows: dict) -> None:
    if windows.get('dhcp') is True:
        device.use_dhcp()
        return
    try:
        address = windows.get('address')
        gateway = windows.get('gateway')
        dns = windows.get('dns')
        device.configure(IPv4Interface(address) if address else None,
                         IPv4Address(gateway) if gateway else None,
                         IPv4Address(dns) if dns else None)
    except (ValueError, AddressError):
        raise ProjectError('bad-pc-address', name=device.name) from None


def _configure_linux(device, system, linux) -> None:
    if not isinstance(system, LinuxSystem) or not isinstance(linux, dict):
        raise ProjectError('bad-linux', name=device.name)
    password = linux.get('password')
    history = linux.get('history', {})
    if not (isinstance(password, str) and len(password) == 64) or not isinstance(
            history, dict) or not all(isinstance(lines, list) and all(
                isinstance(line, str) for line in lines) for lines in history.values()):
        raise ProjectError('bad-linux', name=device.name)
    try:
        system.set_account(str(linux.get('user')), None)
        if linux.get('dhcp') is not False:
            device.use_dhcp()
        else:
            address, gateway, dns = (linux.get(key) for key in ('address', 'gateway', 'dns'))
            device.configure(IPv4Interface(address) if address else None,
                             IPv4Address(gateway) if gateway else None,
                             IPv4Address(dns) if dns else None)
    except (ValueError, AddressError):
        raise ProjectError('bad-linux', name=device.name) from None
    system.password = password
    system.admin_successful = linux.get('admin_successful') is True
    system.history_files = {str(user): list(lines) for user, lines in history.items()}


def _configure_internet(device, settings) -> None:
    address = settings.get('address') if isinstance(settings, dict) else None
    if address is None:
        return
    try:
        if not isinstance(address, str):
            raise ValueError(address)
        device.set_address(IPv4Interface(address))
    except (ValueError, AddressError):
        raise ProjectError('bad-internet-address', name=device.name) from None


def _plug(project: Project, number: int, entry) -> None:
    if not isinstance(entry, list) or len(entry) != 4 or not all(
            isinstance(word, str) for word in entry):
        raise ProjectError('bad-link', number=number)
    ends = []
    for name, port in (entry[:2], entry[2:]):
        device = project.devices.get(name)
        if device is None:
            raise ProjectError('link-device', number=number, name=name)
        if port not in device.ports:
            raise ProjectError('link-port', number=number, name=name, port=port)
        ends.append(device.ports[port])
    try:
        project.lab.plug(*ends)
    except LabError as error:
        raise ProjectError(error.code, **error.data) from None


def _boot(project: Project, entry: dict) -> None:
    """Start an IOS device on its saved running-config, then put back what NVRAM held."""
    name = entry['name']
    ios = entry['ios']
    system = project.systems[name]
    if not isinstance(ios, dict):
        raise ProjectError('bad-ios', name=name)
    running = _lines(ios.get('running'), name)
    startup = _lines(ios.get('startup'), name)
    for line in system.boot(running):
        project.refused.append((name, line))
    system.startup = startup
    system.saved_at = ios.get('saved_at') if isinstance(ios.get('saved_at'), str) else None
    system.dirty = ios.get('modified') is True
    methods = ios.get('methods', {})
    if isinstance(methods, dict):
        system.settings.methods.update(
            {key: value for key, value in methods.items() if value in ('manual', 'NVRAM')})


def _boot_fortios(project: Project, entry: dict) -> None:
    """Start a FortiGate on its saved configuration, with its admin's password."""
    name = entry['name']
    fortios = entry['fortios']
    system = project.systems[name]
    if not isinstance(fortios, dict) or not isinstance(system, FortiosSystem):
        raise ProjectError('bad-fortios', name=name)
    lines = fortios.get('config', [])
    password = fortios.get('password')
    if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
        raise ProjectError('bad-fortios', name=name)
    if password is not None and not (isinstance(password, str) and len(password) == 64):
        raise ProjectError('bad-fortios', name=name)
    for line in system.boot(lines):
        project.refused.append((name, line))
    system.password = password
    system.dirty = False


def _lines(value, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, list) or not all(isinstance(line, str) for line in value):
        raise ProjectError('bad-ios', name=name)
    return '\n'.join(value)
