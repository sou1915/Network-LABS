"""The DHCP server's commands on an IOS router, as `?` lists them.

The help texts come from real routers' `?` and Cisco's own YANG models; docs/FIDELITY.md
gives the sources, and the few texts no source showed.
"""

from __future__ import annotations

ADDRESSES = 8  # default-router and dns-server take up to eight addresses


def _addresses(help_text: str, action: str, depth: int = 1) -> str:
    """Up to eight addresses, one after the other, each of which may end the command."""
    return '\n'.join(f'{"  " * level}HOST  {help_text}  -> {action}'
                     for level in range(depth, depth + ADDRESSES))


def _lease(action: str, depth: int) -> str:
    indent = '  ' * depth
    return f'''
{indent}<0-365>=days  Days  -> {action}
{indent}  <0-23>=hours  Hours  -> {action}
{indent}    <0-59>=minutes  Minutes  -> {action}
{indent}infinite  Infinite lease  -> {action}'''


GLOBAL = '''
ip
  dhcp               Configure DHCP server and relay parameters
    excluded-address  Prevent DHCP from assigning certain addresses
      A.B.C.D=low    Low IP address                                  -> ip_dhcp_excluded_address
        A.B.C.D=high  High IP address                                -> ip_dhcp_excluded_address
      vrf            VRF name for excluded address range
        ...                                                          -> not_simulated
    pool             Configure DHCP address pools
      WORD=name      Pool name                                       -> ip_dhcp_pool
no
  ip
    dhcp             Configure DHCP server and relay parameters
      excluded-address  Prevent DHCP from assigning certain addresses
        A.B.C.D=low  Low IP address                                  -> no_ip_dhcp_excluded_address
          A.B.C.D=high  High IP address                              -> no_ip_dhcp_excluded_address
        vrf          VRF name for excluded address range
          ...                                                        -> not_simulated
      pool           Configure DHCP address pools
        WORD=name    Pool name                                       -> no_ip_dhcp_pool
'''

POOL = '\n'.join([
    'default-router  Default routers',
    _addresses("Router's name or IP address", 'default_router'),
    'dns-server  DNS servers',
    _addresses("Server's name or IP address", 'dns_server'),
    '''domain-name          Domain name
  WORD=name          Domain name                                     -> domain_name
exit                 Exit from DHCP pool configuration mode          -> exit_mode
lease                Address lease time''',
    _lease('lease', 1),
    '''network              Network number and mask
  A.B.C.D=number     Network number in dotted-decimal notation       -> network
    MASK=mask        Network mask or prefix length                   -> network
no                   Negate a command or set its defaults
  default-router     Default routers                                 -> no_default_router''',
    _addresses("Router's name or IP address", 'no_default_router', 2),
    '  dns-server  DNS servers  -> no_dns_server',
    _addresses("Server's name or IP address", 'no_dns_server', 2),
    '''  domain-name        Domain name                                     -> no_domain_name
    WORD=name        Domain name                                     -> no_domain_name
  lease              Address lease time                              -> no_lease''',
    _lease('no_lease', 2),
    '''  network            Network number and mask                         -> no_network
    A.B.C.D=number   Network number in dotted-decimal notation       -> no_network
      MASK=mask      Network mask or prefix length                   -> no_network''',
])

# What `?` lists in a pool that the lab does not simulate (help texts of a real router).
POOL_UNSIMULATED = (
    ('accounting', 'Send Accounting Start/Stop messages'),
    ('bootfile', 'Boot file name'),
    ('class', 'Specify a DHCP class'),
    ('client-identifier', 'Client identifier'),
    ('client-name', 'Client name'),
    ('hardware-address', 'Client hardware address'),
    ('host', 'Client IP address and mask'),
    ('import', 'Programatically importing DHCP option parameters'),
    ('netbios-name-server', 'NetBIOS (WINS) name servers'),
    ('netbios-node-type', 'NetBIOS node type'),
    ('next-server', 'Next server in boot process'),
    ('odap', 'Configure ODAP'),
    ('option', 'Raw DHCP options'),
    ('origin', 'Configure the origin of the pool'),
    ('relay', 'Function as a DHCP relay'),
    ('remember', 'Remember released bindings'),
    ('renew', 'Configure renewal policy'),
    ('server', 'Configure the server ID option value'),
    ('subnet', 'Subnet allocation commands'),
    ('update', 'Dynamic updates'),
    ('utilization', 'Configure various utilization parameters'),
    ('vrf', 'Associate this pool with a VRF'),
)


def _unsimulated(indent: str) -> str:
    return '\n'.join(f'{indent}{token}  {text}  -> not_simulated\n'
                     f'{indent}  ...  -> not_simulated' for token, text in POOL_UNSIMULATED)


POOL_MORE = _unsimulated('') + '\nno\n' + _unsimulated('  ')

EXEC = '''
show
  ip
    dhcp             Show items in the DHCP database
      binding        DHCP address bindings                           -> show_ip_dhcp_binding
        ...                                                          -> not_simulated
      conflict       DHCP address conflicts                          -> show_ip_dhcp_conflict
        ...                                                          -> not_simulated
      database       DHCP database agents                            -> not_simulated
        ...                                                          -> not_simulated
      import         Show Imported Parameters                        -> not_simulated
        ...                                                          -> not_simulated
      pool           DHCP pools information                          -> show_ip_dhcp_pool
        WORD=name    Pool name                                       -> show_ip_dhcp_pool
      relay          Miscellaneous DHCP relay information            -> not_simulated
        ...                                                          -> not_simulated
      server         Miscellaneous DHCP server information           -> not_simulated
        ...                                                          -> not_simulated
'''

PRIVILEGED = '''
clear
  ip                 IP
    dhcp             Delete items from the DHCP database
      binding        DHCP address bindings
        *            Clear all automatic bindings                    -> clear_ip_dhcp_binding
        A.B.C.D=ip   Clear a specific binding                        -> clear_ip_dhcp_binding
        vrf          DHCP vrf bindings
          ...                                                        -> not_simulated
      conflict       DHCP address conflicts
        *            Clear all conflicts                             -> clear_ip_dhcp_conflict
        A.B.C.D=ip   Clear a specific conflict                       -> clear_ip_dhcp_conflict
        vrf          DHCP vrf conflicts
          ...                                                        -> not_simulated
      ...                                                            -> not_simulated
    ...                                                              -> not_simulated
'''
