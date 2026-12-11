"""IOS commands the lab does not simulate, so that a real command never reads as a typo.

`?` lists them with IOS's help text; typed, they get the lab's own sentence, in French.
`...` (cli/grammar.py) stands for the words the real command takes after them. Their help
texts are listed in docs/FIDELITY.md.
"""

from __future__ import annotations

from ...cli.grammar import MORE, Node
from ...cli.reply import fail
from .handlers import command
from .text import lab_line

PIPE = '|'

EXEC = '''
connect              Open a terminal connection
  ...                                                                -> not_simulated
ping
  WORD
    ...                                                              -> not_simulated
show
  access-lists       List access lists                               -> not_simulated
    ...                                                              -> not_simulated
  arp
    ...                                                              -> not_simulated
  cdp                CDP information                                 -> not_simulated
    ...                                                              -> not_simulated
  clock
    ...                                                              -> not_simulated
  controllers        Interface controller status                     -> not_simulated
    ...                                                              -> not_simulated
  flash:             display information about flash: file system    -> not_simulated
    ...                                                              -> not_simulated
  hosts              IP domain-name, lookup style, nameservers, and host table
                     -> not_simulated
    ...                                                              -> not_simulated
  interfaces         Interface status and configuration              -> not_simulated
    ...                                                              -> not_simulated
  inventory          Show the physical inventory                     -> not_simulated
  ip
    access-lists     List IP access lists                            -> not_simulated
      ...                                                            -> not_simulated
    arp
      ...                                                            -> not_simulated
    dhcp             Show items in the DHCP database
      ...                                                            -> not_simulated
    interface                                                        -> not_simulated
      ...                                                            -> not_simulated
      brief
        ...                                                          -> not_simulated
    protocols        IP routing protocol process parameters and statistics  -> not_simulated
    route
      ...                                                            -> not_simulated
    ssh              Information on SSH                              -> not_simulated
  logging            Show the contents of logging buffers            -> not_simulated
  privilege          Show current privilege level                    -> not_simulated
  processes          Active process statistics                       -> not_simulated
    ...                                                              -> not_simulated
  protocols          Active network routing protocols                -> not_simulated
    ...                                                              -> not_simulated
  sessions           Information about Telnet connections            -> not_simulated
  terminal           Display terminal configuration parameters       -> not_simulated
  users              Display information about terminal lines        -> not_simulated
    ...                                                              -> not_simulated
  version            System hardware and software status            -> not_simulated
ssh                  Open a secure shell client connection
  ...                                                                -> not_simulated
telnet               Open a telnet connection
  ...                                                                -> not_simulated
terminal             Set terminal line parameters
  ...                                                                -> not_simulated
traceroute
  WORD
    ...                                                              -> not_simulated
'''

ROUTER_EXEC = '''
show
  ip
    eigrp            IP-EIGRP show commands
      ...                                                            -> not_simulated
    nat              IP NAT information
      ...                                                            -> not_simulated
    ospf             OSPF information                                -> not_simulated
      ...                                                            -> not_simulated
    rip              IP RIP show commands
      ...                                                            -> not_simulated
  ipv6               IPv6 information
    ...                                                              -> not_simulated
  standby            HSRP information                                -> not_simulated
    ...                                                              -> not_simulated
'''

SWITCH_EXEC = '''
show
  etherchannel       EtherChannel information                        -> not_simulated
    ...                                                              -> not_simulated
  mac
    address-table
      ...                                                            -> not_simulated
  port-security      Show secure port information                    -> not_simulated
    ...                                                              -> not_simulated
  spanning-tree      Spanning tree topology                          -> not_simulated
    ...                                                              -> not_simulated
  vlan
    ...                                                              -> not_simulated
  vtp                VTP information
    ...                                                              -> not_simulated
'''

PRIVILEGED = '''
clock                Manage the system clock
  ...                                                                -> not_simulated
copy
  running-config
    flash:           Copy to flash: file system                      -> not_simulated
    tftp:            Copy to tftp: file system                       -> not_simulated
  startup-config
    flash:           Copy to flash: file system                      -> not_simulated
    tftp:            Copy to tftp: file system                       -> not_simulated
debug                Debugging functions (see also 'undebug')
  ...                                                                -> not_simulated
show
  running-config
    ...                                                              -> not_simulated
undebug              Disable debugging functions (see also 'debug')
  ...                                                                -> not_simulated
'''

CONFIG = '''
access-list          Add an access list entry
  ...                                                                -> not_simulated
cdp                  Global CDP configuration subcommands
  ...                                                                -> not_simulated
clock                Configure time-of-day clock
  ...                                                                -> not_simulated
crypto               Encryption module
  ...                                                                -> not_simulated
interface
  range              interface range command
    ...                                                              -> not_simulated
ip
  access-list        Named access-list
    ...                                                              -> not_simulated
  dhcp               Configure DHCP server and relay parameters
    ...                                                              -> not_simulated
  domain
    name             Define the default domain name
      ...                                                            -> not_simulated
  domain-name        Define the default domain name
    ...                                                              -> not_simulated
  http               HTTP server configuration
    ...                                                              -> not_simulated
  name-server        Specify address of name server to use
    ...                                                              -> not_simulated
  ssh                Configure ssh options
    ...                                                              -> not_simulated
lldp                 Global LLDP configuration subcommands
  ...                                                                -> not_simulated
logging              Modify message logging facilities
  ...                                                                -> not_simulated
ntp                  Configure NTP
  ...                                                                -> not_simulated
username             Establish User Name Authentication
  ...                                                                -> not_simulated
no
  access-list        Add an access list entry
    ...                                                              -> not_simulated
  cdp                Global CDP configuration subcommands
    ...                                                              -> not_simulated
  ip
    access-list      Named access-list
      ...                                                            -> not_simulated
    dhcp             Configure DHCP server and relay parameters
      ...                                                            -> not_simulated
    domain
      name           Define the default domain name                  -> not_simulated
    domain-name      Define the default domain name                  -> not_simulated
    http             HTTP server configuration
      ...                                                            -> not_simulated
    name-server      Specify address of name server to use           -> not_simulated
      ...                                                            -> not_simulated
    ssh              Configure ssh options
      ...                                                            -> not_simulated
  lldp               Global LLDP configuration subcommands
    ...                                                              -> not_simulated
  logging            Modify message logging facilities
    ...                                                              -> not_simulated
  ntp                Configure NTP
    ...                                                              -> not_simulated
  username           Establish User Name Authentication
    ...                                                              -> not_simulated
'''

ROUTER_CONFIG = '''
ip
  nat                NAT configuration commands
    ...                                                              -> not_simulated
ipv6                 Global IPv6 configuration commands
  ...                                                                -> not_simulated
router               Enable a routing process
  bgp                Border Gateway Protocol (BGP)
    ...                                                              -> not_simulated
  eigrp              Enhanced Interior Gateway Routing Protocol (EIGRP)
    ...                                                              -> not_simulated
  ospf               Open Shortest Path First (OSPF)
    ...                                                              -> not_simulated
  rip                Routing Information Protocol (RIP)              -> not_simulated
no
  ip
    nat              NAT configuration commands
      ...                                                            -> not_simulated
  ipv6               Global IPv6 configuration commands
    ...                                                              -> not_simulated
  router             Enable a routing process
    bgp              Border Gateway Protocol (BGP)
      ...                                                            -> not_simulated
    eigrp            Enhanced Interior Gateway Routing Protocol (EIGRP)
      ...                                                            -> not_simulated
    ospf             Open Shortest Path First (OSPF)
      ...                                                            -> not_simulated
    rip              Routing Information Protocol (RIP)              -> not_simulated
'''

SWITCH_CONFIG = '''
spanning-tree        Spanning Tree Subsystem
  ...                                                                -> not_simulated
vtp                  Configure global VTP state
  ...                                                                -> not_simulated
no
  spanning-tree      Spanning Tree Subsystem
    ...                                                              -> not_simulated
  vtp                Configure global VTP state
    ...                                                              -> not_simulated
'''

INTERFACE = '''
bandwidth            Set bandwidth informational parameter
  ...                                                                -> not_simulated
cdp                  CDP interface subcommands
  ...                                                                -> not_simulated
ip
  access-group       Specify access control for packets
    ...                                                              -> not_simulated
  helper-address     Specify a destination address for UDP broadcasts
    ...                                                              -> not_simulated
  nat                NAT interface commands
    ...                                                              -> not_simulated
  ospf               OSPF interface commands
    ...                                                              -> not_simulated
ipv6                 IPv6 interface subcommands
  ...                                                                -> not_simulated
standby              HSRP interface configuration commands
  ...                                                                -> not_simulated
no
  bandwidth          Set bandwidth informational parameter           -> not_simulated
    ...                                                              -> not_simulated
  cdp                CDP interface subcommands
    ...                                                              -> not_simulated
  ip
    access-group     Specify access control for packets
      ...                                                            -> not_simulated
    helper-address   Specify a destination address for UDP broadcasts  -> not_simulated
      ...                                                            -> not_simulated
    nat              NAT interface commands
      ...                                                            -> not_simulated
    ospf             OSPF interface commands
      ...                                                            -> not_simulated
  ipv6               IPv6 interface subcommands
    ...                                                              -> not_simulated
  standby            HSRP interface configuration commands
    ...                                                              -> not_simulated
'''

SWITCHPORT = '''
cdp                  CDP interface subcommands
  ...                                                                -> not_simulated
channel-group        Etherchannel/port bundling configuration
  ...                                                                -> not_simulated
spanning-tree        Spanning Tree Subsystem
  ...                                                                -> not_simulated
switchport
  port-security      Security related command                        -> not_simulated
    ...                                                              -> not_simulated
  voice              Voice appliance attributes
    ...                                                              -> not_simulated
no
  cdp                CDP interface subcommands
    ...                                                              -> not_simulated
  channel-group      Etherchannel/port bundling configuration        -> not_simulated
  spanning-tree      Spanning Tree Subsystem
    ...                                                              -> not_simulated
  switchport
    port-security    Security related command                        -> not_simulated
      ...                                                            -> not_simulated
    voice            Voice appliance attributes
      ...                                                            -> not_simulated
'''

LINE = '''
login
  ...                                                                -> not_simulated
  local              Local password checking                         -> not_simulated
'''


def add_pipes(node: Node) -> None:
    """Every show command takes IOS's output modifiers (`| include …`): `?` lists them, and
    the lab says it does not simulate them."""
    for child in node.children:
        if child.token not in (PIPE, MORE):
            add_pipes(child)
    if node.action is not None and node.child(PIPE) is None:
        rest = Node(MORE, action='not_simulated')
        node.children.append(Node(PIPE, 'Output modifiers', children=[rest]))


@command
def not_simulated(session, parsed):
    """The lab's own sentence, where a real device would run the command."""
    typed = ' '.join(parsed.words)
    if parsed.node.token == MORE:
        return fail(lab_line('not_simulated_rest', command=typed))
    return fail(lab_line('not_simulated', command=typed, kind=session.device.kind))
