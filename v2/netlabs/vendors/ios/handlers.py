"""The IOS command handlers: a tree's `-> name` calls HANDLERS[name](session, parsed)."""

from __future__ import annotations

import importlib
from typing import Callable

HANDLERS: dict[str, Callable] = {}
MODULES = ('acl_commands', 'config_commands', 'dhcp_commands', 'dns_commands', 'exec_commands',
           'filters', 'interface_commands', 'line_commands', 'nat_commands', 'ospf_commands',
           'ospf_database', 'ospf_interfaces', 'ospf_show', 'ranges', 'show', 'unsimulated',
           'xe_commands', 'xe_show')


def command(function: Callable) -> Callable:
    HANDLERS[function.__name__] = function
    return function


for _module in MODULES:  # each module registers its handlers with @command
    importlib.import_module(f'{__package__}.{_module}')
