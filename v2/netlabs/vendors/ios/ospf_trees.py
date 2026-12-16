"""OSPF's commands on an IOS router, as `?` lists them: `router ospf` and its mode, `ip ospf`
on an interface, the `show ip ospf` family and `clear ip ospf process`.

The help texts come from real routers' `?` (IOS 15) and Cisco's YANG model; docs/FIDELITY.md
gives the sources and the few texts no source showed. What the lab does not simulate is
listed with `...`: typed, the lab says so.
"""

from __future__ import annotations

CONFIG = '''
router               Enable a routing process
  ospf               Open Shortest Path First (OSPF)
    <1-65535>=pid    Process ID                                      -> router_ospf
      vrf            VPN Routing/Forwarding Instance
        ...                                                          -> not_simulated
no
  router             Enable a routing process
    ospf             Open Shortest Path First (OSPF)
      <1-65535>=pid  Process ID                                      -> no_router_ospf
        vrf          VPN Routing/Forwarding Instance
          ...                                                        -> not_simulated
'''

# `router ospf` mode: what `?` lists there that the lab does not simulate.
ROUTER_UNSIMULATED = (
    ('address-family', 'Enter Address Family command mode'),
    ('bfd', 'BFD configuration commands'),
    ('capability', 'Enable specific OSPF feature'),
    ('compatible', 'OSPF compatibility list'),
    ('default-metric', 'Set metric of redistributed routes'),
    ('discard-route', 'Enable or disable discard-route installation'),
    ('distance', 'Define an administrative distance'),
    ('distribute-list', 'Filter networks in routing updates'),
    ('domain-id', 'OSPF domain-id'),
    ('domain-tag', 'OSPF domain-tag'),
    ('event-log', 'OSPF Event Logging'),
    ('ignore', 'Do not complain about specific event'),
    ('ispf', 'Enable incremental SPF computation'),
    ('limit', 'Limit a specific OSPF feature'),
    ('local-rib-criteria', 'Enable or disable usage of local RIB as route criteria'),
    ('max-lsa', 'maximum number of LSAs OSPF process will receive'),
    ('max-metric', 'Set maximum metric'),
    ('maximum-paths', 'Forward packets over multiple paths'),
    ('mpls', 'Configure MPLS routing protocol parameters'),
    ('neighbor', 'Specify a neighbor router'),
    ('nsf', 'Non-stop forwarding'),
    ('prefix-priority', 'OSPF prefix priority'),
    ('prefix-suppression', 'OSPF prefix suppression'),
    ('priority', 'OSPF topology priority'),
    ('queue-depth', 'OSPF Hello/Router process queue depth'),
    ('redistribute', 'Redistribute information from another routing protocol'),
    ('shutdown', 'Shutdown the OSPF protocol under the current instance'),
    ('snmp', 'Modify snmp parameters'),
    ('summary-address', 'Configure IP address summaries'),
    ('timers', 'Adjust routing timers'),
    ('traffic-share', 'How to compute traffic share over alternate paths'),
    ('ttl-security', 'TTL security check'),
)
# what follows `interface-id` is known: so `interface Gi0/1`, typed here, leaves the mode
INTERFACE_ID = ('interface-id  Source of the interface ID',
                '  snmp-if-index  SNMP MIB ifIndex  -> not_simulated')
ONLY_POSITIVE = (('default', 'Set a command to its defaults'),
                 ('help', 'Description of the interactive help system'))
AREA_UNSIMULATED = (
    ('authentication', 'Enable authentication'),
    ('capability', 'Enable area specific capability'),
    ('default-cost', 'Set the summary default-cost of a NSSA/stub area'),
    ('filter-list', 'Filter networks between OSPF areas'),
    ('nssa', 'Specify a NSSA area'),
    ('range', 'Summarize routes matching address/mask (border routers only)'),
    ('sham-link', 'Define a sham link and its parameters'),
    ('stub', 'Specify a stub area'),
    ('virtual-link', 'Define a virtual link and its parameters'),
)


def _unsimulated(pairs, depth: int) -> str:
    """Each command of PAIRS at DEPTH: not simulated, alone or with what follows it."""
    indent = '  ' * depth
    return '\n'.join(f'{indent}{token}  {text}  -> not_simulated\n'
                     f'{indent}  ...  -> not_simulated' for token, text in pairs)


def _area(depth: int, negative: bool) -> str:
    """`area ID ...`: the area IDs, then what follows them (not simulated)."""
    indent = '  ' * depth
    end = '  -> not_simulated' if negative else ''  # `no area 1` alone removes it all
    lines = [f'{indent}area  OSPF area parameters']
    for token, text in (('<0-4294967295>', 'OSPF area ID as a decimal value'),
                        ('A.B.C.D', 'OSPF area ID in IP address format')):
        lines.append(f'{indent}  {token}  {text}{end}')
        lines.append(_unsimulated(AREA_UNSIMULATED, depth + 2))
    return '\n'.join(lines)


def _originate(depth: int, left: tuple, action: str) -> list[str]:
    """`default-information originate`'s options, in any order, each typed once."""
    indent = '  ' * depth
    lines = []
    for option in left:
        rest = tuple(other for other in left if other != option)
        if option == 'always':
            lines.append(f'{indent}always  Always advertise default route  -> {action}')
            lines += _originate(depth + 1, rest, action)
        elif option == 'metric':
            lines += [f'{indent}metric  OSPF default metric',
                      f'{indent}  <0-16777214>=metric  OSPF metric  -> {action}']
            lines += _originate(depth + 2, rest, action)
        else:
            lines += [f'{indent}metric-type  OSPF metric type for default routes',
                      f'{indent}  <1-2>=metric_type  OSPF Link State type  -> {action}']
            lines += _originate(depth + 2, rest, action)
    lines += [f'{indent}route-map  Route-map reference', f'{indent}  ...  -> not_simulated']
    return lines


ROUTER_COMMANDS = '''
auto-cost            Calculate OSPF interface cost according to bandwidth  -> auto_cost
  reference-bandwidth  Use reference bandwidth method to assign OSPF cost
    <1-4294967>=mbps  The reference bandwidth in terms of Mbits per second  -> auto_cost
default-information  Control distribution of default information
  originate          Distribute a default route                      -> default_information
exit                 Exit from routing protocol configuration mode   -> exit_mode
log-adjacency-changes  Log changes in adjacency state                -> log_adjacency_changes
  detail             Log all state changes                           -> log_adjacency_changes
network              Enable routing on an IP network
  A.B.C.D=address    Network number
    A.B.C.D=wildcard  OSPF wild card bits
      area           Set the OSPF area ID
        <0-4294967295>=area  OSPF area ID as a decimal value         -> ospf_network
        A.B.C.D=area  OSPF area ID in IP address format              -> ospf_network
passive-interface    Suppress routing updates on an interface
  INTERFACE=name                                                     -> passive_interface
  default            Suppress routing updates on all interfaces      -> passive_interface
router-id            router-id for this OSPF process
  A.B.C.D=id         OSPF router-id in IP address format             -> router_id
no                   Negate a command or set its defaults
  auto-cost          Calculate OSPF interface cost according to bandwidth  -> not_simulated
    reference-bandwidth  Use reference bandwidth method to assign OSPF cost  -> no_auto_cost
  default-information  Control distribution of default information
    originate        Distribute a default route                      -> no_default_information
      ...                                                            -> not_simulated
  log-adjacency-changes  Log changes in adjacency state              -> no_log_adjacency_changes
    detail           Log all state changes                           -> no_log_adjacency_changes
  network            Enable routing on an IP network
    A.B.C.D=address  Network number
      A.B.C.D=wildcard  OSPF wild card bits
        area         Set the OSPF area ID
          <0-4294967295>=area  OSPF area ID as a decimal value       -> no_ospf_network
          A.B.C.D=area  OSPF area ID in IP address format            -> no_ospf_network
  passive-interface  Suppress routing updates on an interface
    INTERFACE=name                                                   -> no_passive_interface
    default          Suppress routing updates on all interfaces      -> no_passive_interface
  router-id          router-id for this OSPF process                 -> no_router_id
    A.B.C.D=id       OSPF router-id in IP address format             -> no_router_id
'''

ROUTER = '\n'.join([
    ROUTER_COMMANDS,
    'default-information',
    '  originate',
    '\n'.join(_originate(2, ('always', 'metric', 'metric-type'), 'default_information')),
    _area(0, False),
    _unsimulated(ROUTER_UNSIMULATED + ONLY_POSITIVE, 0),
    *INTERFACE_ID,
    'no',
    _area(1, True),
    _unsimulated(ROUTER_UNSIMULATED, 1),
    *(f'  {line}' for line in INTERFACE_ID),
])


def _secondaries(depth: int) -> str:
    indent = '  ' * depth
    return (f'{indent}secondaries  Include or exclude secondary IP addresses\n'
            f'{indent}  ...  -> not_simulated')


INTERFACE_UNSIMULATED = (
    ('authentication', 'Enable authentication'),
    ('authentication-key', 'Authentication password (key)'),
    ('bfd', 'Enable BFD on this interface'),
    ('database-filter', 'Filter OSPF LSA during synchronization and flooding'),
    ('demand-circuit', 'OSPF Demand Circuit'),
    ('flood-reduction', 'OSPF Flood Reduction'),
    ('lls', 'Link-local Signaling (LLS) support'),
    ('message-digest-key', 'Message digest authentication password (key)'),
    ('prefix-suppression', 'OSPF prefix suppression'),
    ('resync-timeout', 'Interval after which adjacency is reset if oob-resync is not started'),
    ('retransmit-interval', 'Time between retransmitting lost link state advertisements'),
    ('shutdown', "Set OSPF protocol's state to disable under current interface"),
    ('transmit-delay', 'Link state transmit delay'),
    ('ttl-security', 'TTL security check'),
)
NETWORK_TYPES = '''
      broadcast      Specify OSPF broadcast multi-access network     -> ip_ospf_network
      non-broadcast  Specify OSPF NBMA network                       -> not_simulated
      point-to-multipoint  Specify OSPF point-to-multipoint network  -> not_simulated
        ...                                                          -> not_simulated
      point-to-point  Specify OSPF point-to-point network            -> ip_ospf_network
'''
INTERFACE_COMMANDS = '''
ip
  ospf               OSPF interface commands
    <1-65535>=pid    Process ID
      area           Set the OSPF area ID
        <0-4294967295>=area  OSPF area ID as a decimal value         -> ip_ospf_area
{secondaries}
        A.B.C.D=area  OSPF area ID in IP address format              -> ip_ospf_area
{secondaries}
    cost             Interface cost
      <1-65535>=cost  Cost                                           -> ip_ospf_cost
    dead-interval    Interval after which a neighbor is declared dead
      <1-65535>=seconds  Seconds                                     -> ip_ospf_dead_interval
      minimal        Set to 1 second
        ...                                                          -> not_simulated
    hello-interval   Time between HELLO packets
      <1-65535>=seconds  Seconds                                     -> ip_ospf_hello_interval
    mtu-ignore       Ignores the MTU in DBD packets                  -> ip_ospf_mtu_ignore
    network          Network type{types}
    priority         Router priority
      <0-255>=priority  Priority                                     -> ip_ospf_priority
{unsimulated}
no
  ip
    ospf             OSPF interface commands
      <1-65535>=pid  Process ID
        area         Set the OSPF area ID                            -> no_ip_ospf_area
          <0-4294967295>=area  OSPF area ID as a decimal value       -> no_ip_ospf_area
          A.B.C.D=area  OSPF area ID in IP address format            -> no_ip_ospf_area
      cost           Interface cost                                  -> no_ip_ospf_cost
        <1-65535>    Cost                                            -> no_ip_ospf_cost
      dead-interval  Interval after which a neighbor is declared dead  -> no_ip_ospf_dead_interval
        <1-65535>    Seconds                                         -> no_ip_ospf_dead_interval
      hello-interval  Time between HELLO packets                     -> no_ip_ospf_hello_interval
        <1-65535>    Seconds                                         -> no_ip_ospf_hello_interval
      mtu-ignore     Ignores the MTU in DBD packets                  -> no_ip_ospf_mtu_ignore
      network        Network type                                    -> no_ip_ospf_network
      priority       Router priority                                 -> no_ip_ospf_priority
        <0-255>      Priority                                        -> no_ip_ospf_priority
{no_unsimulated}
'''
INTERFACE = INTERFACE_COMMANDS.format(
    secondaries=_secondaries(5), types=NETWORK_TYPES.rstrip(),
    unsimulated=_unsimulated(INTERFACE_UNSIMULATED, 2),
    no_unsimulated=_unsimulated(INTERFACE_UNSIMULATED, 3))

# `show ip ospf ?`: what the lab does not simulate.
SHOW_UNSIMULATED = (
    ('events', 'OSPF event information'),
    ('flood-list', 'Link state flood list'),
    ('max-metric', 'Max-metric origination information'),
    ('mpls', 'MPLS related information'),
    ('nsf', 'Non-stop forwarding state information'),
    ('request-list', 'Link state request list'),
    ('retransmission-list', 'Link state retransmission list'),
    ('rib', 'Routing Information Base (RIB)'),
    ('sham-links', 'Sham link information'),
    ('statistics', 'Various OSPF Statistics'),
    ('summary-address', 'Summary-address redistribution Information'),
    ('timers', 'OSPF timers information'),
    ('topology-info', 'Topology Info'),
    ('traffic', 'Traffic related statistics'),
    ('virtual-links', 'Virtual link information'),
)
DATABASE_UNSIMULATED = (
    ('adv-router', 'Advertising Router link states'),
    ('database-summary', 'Summary of database'),
    ('nssa-external', 'NSSA External link states'),
    ('opaque-area', 'Opaque Area link states'),
    ('opaque-as', 'Opaque AS link states'),
    ('opaque-link', 'Opaque Link-Local link states'),
    ('self-originate', 'Self-originated link states'),
)
DATABASE_TYPES = (
    ('asbr-summary', 'ASBR Summary link states'),
    ('external', 'External link states'),
    ('network', 'Network link states'),
    ('router', 'Router link states'),
    ('summary', 'Network Summary link states'),
)
SHOW_COMMANDS = '''
border-routers       Border and Boundary Router Information          -> show_ip_ospf_border_routers
database             Database summary                                -> show_ip_ospf_database
{types}
{database}
interface            Interface information                           -> show_ip_ospf_interface
  INTERFACE=name                                                     -> show_ip_ospf_interface
  brief              Brief summary of OSPF interface information     -> show_ip_ospf_interface
  ...                                                                -> not_simulated
neighbor             Neighbor list                                   -> show_ip_ospf_neighbor
  INTERFACE=name                                                     -> show_ip_ospf_neighbor
    detail           detail of all neighbors                         -> show_ip_ospf_neighbor
  HOST=neighbor      Neighbor ID                                     -> show_ip_ospf_neighbor
    detail           detail of all neighbors                         -> show_ip_ospf_neighbor
  detail             detail of all neighbors                         -> show_ip_ospf_neighbor
  ...                                                                -> not_simulated
{unsimulated}
'''


def _show(depth: int) -> str:
    """What follows `show ip ospf` (DEPTH 0) or `show ip ospf PID`."""
    types = '\n'.join(f'  {token}  {text}  -> show_ip_ospf_database\n'
                      f'    A.B.C.D=lsid  Link state ID  -> show_ip_ospf_database'
                      for token, text in DATABASE_TYPES)
    text = SHOW_COMMANDS.format(types=types, database=_unsimulated(DATABASE_UNSIMULATED, 1),
                                unsimulated=_unsimulated(SHOW_UNSIMULATED, 0))
    indent = '  ' * depth
    return '\n'.join(indent + line if line.strip() else line for line in text.splitlines())


EXEC = '\n'.join([
    'show',
    '  ip',
    '    ospf  OSPF information  -> show_ip_ospf',
    '      <1-65535>=pid  Process ID number  -> show_ip_ospf',
    '        <0-4294967295>  OSPF area ID as a decimal number',
    '          ...  -> not_simulated',
    '        A.B.C.D  OSPF area ID in IP address format',
    '          ...  -> not_simulated',
    _show(4),
    _show(3),
    '    protocols  IP routing protocol process parameters and statistics  -> show_ip_protocols',
    '      ...  -> not_simulated',
    '    route',
    '      ospf  Open Shortest Path First (OSPF)  -> show_ip_route',
    '        <1-65535>=pid  Process ID  -> show_ip_route',
])

PRIVILEGED = '''
clear
  ip
    ospf             OSPF clear commands
      <1-65535>=pid  Process ID number
        process      Reset OSPF process                              -> clear_ip_ospf_process
        ...                                                          -> not_simulated
      process        Reset OSPF process                              -> clear_ip_ospf_process
      ...                                                            -> not_simulated
'''
