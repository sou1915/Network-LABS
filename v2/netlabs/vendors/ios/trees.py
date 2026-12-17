"""Cisco IOS command trees, as the `?` help of IOS 15 prints them.

Each mode's tree is built from the texts below and from unsimulated.py (the commands the
lab does not simulate). Help texts are IOS's own; the ones checked against a source are
listed in docs/FIDELITY.md.
"""

from __future__ import annotations

from functools import lru_cache

from ...cli.grammar import Node, build
from . import acl_ext_trees as acl_ext
from . import acl_trees as acl
from . import dhcp_trees as dhcp
from . import dns_trees as dns
from . import nat_trees as nat
from . import ospf_trees as ospf
from . import unsimulated as more
from . import xe_trees as xe
from .filters import add_modifiers

USER_EXEC = '''
disable              Turn off privileged commands                    -> disable
enable               Turn on privileged commands                     -> enable
exit                 Exit from the EXEC                              -> logout
logout               Exit from the EXEC                              -> logout
ping                 Send echo messages
  WORD=target        Ping destination address or hostname            -> ping
show                 Show running system information
  arp                ARP table                                       -> show_arp
  clock              Display the system clock                        -> show_clock
  history            Display the session command history             -> show_history
  ip                 IP information
    arp              IP ARP table                                    -> show_arp
    interface        IP interface status and configuration
      brief          Brief summary of IP status and configuration    -> show_ip_interface_brief
    route            IP routing table                                -> show_ip_route
terminal             Set terminal line parameters
  length             Set number of lines on a screen
    <0-512>=lines    Number of lines on screen (0 for no pausing)    -> terminal_length
traceroute           Trace route to destination
  WORD=target        Trace route to destination address or hostname  -> traceroute
'''

PRIVILEGED_EXEC = '''
clear                Reset functions
  arp-cache          Clear the entire ARP cache                      -> clear_arp
configure            Enter configuration mode                        -> configure
  terminal           Configure from the terminal                     -> configure
copy                 Copy from one file to another
  running-config     Copy from current system configuration
    startup-config   Copy to startup configuration                   -> copy_running_startup
  startup-config     Copy from startup configuration
    running-config   Update (merge with) current system configuration  -> copy_startup_running
erase                Erase a filesystem
  startup-config     Erase contents of configuration memory          -> erase_startup
reload               Halt and perform a cold restart                 -> reload
show
  running-config     Current operating configuration                 -> show_running_config
  startup-config     Contents of startup configuration               -> show_startup_config
write                Write running configuration to memory, network, or terminal  -> write_memory
  erase              Erase NV memory                                 -> erase_startup
  memory             Write to NV memory                              -> write_memory
  terminal           Write to terminal                               -> show_running_config
'''

SWITCH_EXEC = '''
show
  mac                MAC configuration
    address-table    MAC forwarding table                            -> show_mac_address_table
      dynamic        dynamic entry type                              -> show_mac_address_table
  vlan               VTP VLAN status                                 -> show_vlan
    brief            VTP all VLAN status in brief                    -> show_vlan
'''

SWITCH_PRIVILEGED = '''
clear
  mac                MAC forwarding table
    address-table    MAC forwarding table                            -> clear_mac
      dynamic        dynamic entry type                              -> clear_mac
'''

CONFIG = '''
banner               Define a login banner
  motd               Set Message of the Day banner
    LINE=text        c banner-text c, where 'c' is a delimiting character  -> banner_motd
do                   To run exec commands in config mode
  LINE=command       Exec Command                                    -> do
enable               Modify enable password parameters
  password           Assign the privileged level password (MAX of 25 characters)
    0                Specifies an UNENCRYPTED password will follow
      LINE=password  The UNENCRYPTED (cleartext) 'enable' password   -> enable_password
    7                Specifies a HIDDEN password will follow
      LINE=hidden    The HIDDEN 'enable' password string             -> enable_password
    LINE=password    The UNENCRYPTED (cleartext) 'enable' password   -> enable_password
  secret             Assign the privileged level secret (MAX of 25 characters)
    0                Specifies an UNENCRYPTED secret will follow
      LINE=secret    The UNENCRYPTED (cleartext) 'enable' secret     -> enable_secret
    5                Specifies a MD5 HASHED secret will follow
      LINE=hashed    The MD5 HASHED 'enable' secret string           -> enable_secret
    LINE=secret      The UNENCRYPTED (cleartext) 'enable' secret     -> enable_secret
end                  Exit from configure mode                        -> end
exit                 Exit from configure mode                        -> end
hostname             Set system's network name
  WORD=name          This system's network name                      -> hostname
interface            Select an interface to configure
  INTERFACE=name                                                     -> interface
  range              interface range command
    INTERFACE=first                                                  -> interface_range
      ...                                                            -> interface_range
    ...                                                              -> interface_range
ip                   Global IP configuration subcommands
  domain             IP DNS Resolver
    lookup           Enable IP Domain Name System hostname translation  -> ip_domain_lookup
  domain-lookup      Enable IP Domain Name System hostname translation  -> ip_domain_lookup
line                 Configure a terminal line
  console            Primary terminal line
    <0-0>=first      First Line number                               -> line
  vty                Virtual terminal
    <0-15>=first     First Line number                               -> line
      <1-15>=last    Last Line number                                -> line
no                   Negate a command or set its defaults
  banner             Define a login banner
    motd             Set Message of the Day banner                   -> no_banner_motd
  enable             Modify enable password parameters
    password         Assign the privileged level password (MAX of 25 characters)
                     -> no_enable_password
    secret           Assign the privileged level secret (MAX of 25 characters)
                     -> no_enable_secret
  hostname           Set system's network name                       -> no_hostname
  interface          Select an interface to configure
    INTERFACE=name                                                   -> no_interface
  ip                 Global IP configuration subcommands
    domain           IP DNS Resolver
      lookup         Enable IP Domain Name System hostname translation  -> no_ip_domain_lookup
    domain-lookup    Enable IP Domain Name System hostname translation  -> no_ip_domain_lookup
  service            Modify use of network based services
    password-encryption  Encrypt system passwords
                     -> no_service_password_encryption
service              Modify use of network based services
  password-encryption  Encrypt system passwords                      -> service_password_encryption
  timestamps         Timestamp debug/log messages
    debug            Timestamp debug messages
      datetime       Timestamp with date and time
        msec         Include milliseconds in timestamp               -> service_timestamps
    log              Timestamp log messages
      datetime       Timestamp with date and time
        msec         Include milliseconds in timestamp               -> service_timestamps
version              Version
  WORD=version       Version number                                  -> version
'''

ROUTER_CONFIG = '''
ip
  route              Establish static routes
    A.B.C.D=network  Destination prefix
      A.B.C.D=mask   Destination prefix mask
        A.B.C.D=next_hop  Forwarding router's address                -> ip_route
          <1-255>=distance  Distance metric for this route           -> ip_route
        INTERFACE=interface                                          -> ip_route
          A.B.C.D=next_hop  Forwarding router's address              -> ip_route
            <1-255>=distance  Distance metric for this route         -> ip_route
          <1-255>=distance  Distance metric for this route           -> ip_route
no
  ip
    route            Establish static routes
      A.B.C.D=network  Destination prefix
        A.B.C.D=mask   Destination prefix mask                       -> no_ip_route
          A.B.C.D=next_hop  Forwarding router's address              -> no_ip_route
          INTERFACE=interface                                        -> no_ip_route
            A.B.C.D=next_hop  Forwarding router's address            -> no_ip_route
'''

SWITCH_CONFIG = '''
ip
  default-gateway    Specify default gateway (if not routing IP)
    A.B.C.D=gateway  IP address of default gateway                   -> ip_default_gateway
no
  ip
    default-gateway  Specify default gateway (if not routing IP)     -> no_ip_default_gateway
  vlan               Vlan commands
    WORD=vlans       ISL VLAN IDs 1-4094                             -> no_vlan
vlan                 Vlan commands
  WORD=vlans         ISL VLAN IDs 1-4094                             -> vlan
'''

INTERFACE_COMMON = '''
description          Interface specific description
  LINE=text          Up to 240 characters describing this interface  -> description
exit                 Exit from interface configuration mode          -> exit_mode
no                   Negate a command or set its defaults
  description        Interface specific description                  -> no_description
  shutdown           Shutdown the selected interface                 -> no_shutdown
shutdown             Shutdown the selected interface                 -> shutdown
'''

IP_ADDRESS = '''
ip                   Interface Internet Protocol config commands
  address            Set the IP address of an interface
    A.B.C.D=address  IP address
      A.B.C.D=mask   IP subnet mask                                  -> ip_address
no
  ip                 Interface Internet Protocol config commands
    address          Set the IP address of an interface              -> no_ip_address
      A.B.C.D=address  IP address
        A.B.C.D=mask   IP subnet mask                                -> no_ip_address
'''

DUPLEX_SPEED = '''
duplex               Configure duplex operation.
  auto               Enable AUTO duplex configuration                -> duplex
  full               Force full duplex operation                     -> duplex
  half               Force half-duplex operation                     -> duplex
speed                Configure speed operation.
  10                 Force 10 Mbps operation                         -> speed
  100                Force 100 Mbps operation                        -> speed
  1000               Force 1000 Mbps operation                       -> speed
  auto               Enable AUTO speed configuration                 -> speed
'''

SUBINTERFACE = '''
encapsulation        Set encapsulation type for an interface
  dot1Q              IEEE 802.1Q Virtual LAN
    <1-4094>=vlan    IEEE 802.1Q VLAN ID                             -> encapsulation
      native         Make this as native VLAN                        -> encapsulation
'''

SWITCHPORT = '''
switchport           Set switching mode characteristics
  access             Set access mode characteristics of the interface
    vlan             Set VLAN when interface is in access mode
      <1-4094>=vlan  VLAN ID of the VLAN when this port is in access mode  -> switchport_access_vlan
  mode               Set trunking mode of the interface
    access           Set trunking mode to ACCESS unconditionally     -> switchport_mode
    dynamic          Set trunking mode to dynamically negotiate access or trunk mode
      auto           Set trunking mode dynamic negotiation parameter to AUTO  -> switchport_mode
      desirable      Set trunking mode dynamic negotiation parameter to DESIRABLE
                     -> switchport_mode
    trunk            Set trunking mode to TRUNK unconditionally      -> switchport_mode
  nonegotiate        Device will not engage in negotiation protocol on this interface
                     -> nonegotiate
  trunk              Set trunking characteristics of the interface
    allowed          Set allowed VLAN characteristics when interface is in trunking mode
      vlan           Set allowed VLANs when interface is in trunking mode
        WORD=vlans   VLAN IDs of the allowed VLANs when this port is in trunking mode
                     -> trunk_allowed
        add          add VLANs to the current list
          WORD=vlans  VLAN IDs of the allowed VLANs when this port is in trunking mode
                     -> trunk_allowed
        all          all VLANs                                       -> trunk_allowed
        except       all VLANs except the following
          WORD=vlans  VLAN IDs of the disallowed VLANs when this port is in trunking mode
                     -> trunk_allowed
        none         no VLANs                                        -> trunk_allowed
        remove       remove VLANs from the current list
          WORD=vlans  VLAN IDs of the disallowed VLANs when this port is in trunking mode
                     -> trunk_allowed
    native           Set trunking native characteristics when interface is in trunking mode
      vlan           Set native VLAN when interface is in trunking mode
        <1-4094>=vlan  VLAN ID of the native VLAN when this port is in trunking mode
                     -> trunk_native
no
  switchport         Set switching mode characteristics
    access           Set access mode characteristics of the interface
      vlan           Set VLAN when interface is in access mode       -> no_switchport_access_vlan
    mode             Set trunking mode of the interface              -> no_switchport_mode
    nonegotiate      Device will not engage in negotiation protocol on this interface
                     -> no_nonegotiate
    trunk            Set trunking characteristics of the interface
      allowed        Set allowed VLAN characteristics when interface is in trunking mode
        vlan         Set allowed VLANs when interface is in trunking mode  -> no_trunk_allowed
      native         Set trunking native characteristics when interface is in trunking mode
        vlan         Set native VLAN when interface is in trunking mode  -> no_trunk_native
'''

VLAN = '''
exit                 Apply changes, bump revision number, and exit mode  -> exit_mode
name                 Ascii name of the VLAN
  WORD=name          The ascii name for the VLAN                     -> vlan_name
no                   Negate a command or set its defaults
  name               Ascii name of the VLAN                          -> no_vlan_name
'''

LINE = '''
exec-timeout         Set the EXEC timeout
  <0-35791>=minutes  Timeout in minutes                              -> exec_timeout
    <0-2147483>=seconds  Timeout in seconds                          -> exec_timeout
exit                 Exit from line configuration mode               -> exit_mode
logging              Modify message logging facilities
  synchronous        Synchronized message output                     -> logging_synchronous
login                Enable password checking                        -> login
no                   Negate a command or set its defaults
  exec-timeout       Set the EXEC timeout                            -> no_exec_timeout
  logging            Modify message logging facilities
    synchronous      Synchronized message output                     -> no_logging_synchronous
  login              Enable password checking                        -> no_login
  password           Set a password                                  -> no_line_password
password             Set a password
  0                  Specifies an UNENCRYPTED password will follow
    LINE=password    The UNENCRYPTED (cleartext) line password       -> line_password
  7                  Specifies a HIDDEN password will follow
    LINE=hidden      The HIDDEN line password string                 -> line_password
  LINE=password      The UNENCRYPTED (cleartext) line password       -> line_password
stopbits             Set async line stop bits
  1                  One stop bit                                    -> stopbits
  ...                                                                -> not_simulated
transport            Define transport protocols for line
  input              Define which protocols to use when connecting to the terminal server
    all              All protocols                                   -> transport_input
    none             No protocols                                    -> transport_input
    ssh              TCP/IP SSH protocol                             -> transport_input
    telnet           TCP/IP Telnet protocol                          -> transport_input
'''


@lru_cache(maxsize=None)
def trees(kind: str, xe_router: bool = False) -> dict[str, Node]:
    """The tree of each mode, for a 'router' (XE_ROUTER: an IOS XE one) or a 'switch'."""
    switch = kind == 'switch'
    user = (USER_EXEC, more.EXEC, dns.EXEC)
    user += ((SWITCH_EXEC, more.SWITCH_EXEC) if switch
             else (more.ROUTER_EXEC, dhcp.EXEC, acl.EXEC, nat.EXEC, ospf.EXEC))
    user += (xe.EXEC,) if xe_router else ()
    privileged = user + (PRIVILEGED_EXEC, more.PRIVILEGED)
    privileged += ((SWITCH_PRIVILEGED,) if switch
                   else (dhcp.PRIVILEGED, acl.PRIVILEGED, nat.PRIVILEGED, ospf.PRIVILEGED))
    config = (CONFIG, more.CONFIG, dns.CONFIG)
    config += ((SWITCH_CONFIG, more.SWITCH_CONFIG) if switch
               else (ROUTER_CONFIG, more.ROUTER_CONFIG, dhcp.GLOBAL, acl.CONFIG, nat.CONFIG,
                     ospf.CONFIG))
    config += (xe.CONFIG,) if xe_router else ()
    found = {
        'user': build(*user),
        'enable': build(*privileged),
        'config': build(*config),
        'line': build(LINE, more.LINE),
    }
    if not switch:
        acl_ext.graft(found['config'], xe_router)  # extended access lists
    for mode in ('user', 'enable'):
        add_modifiers(found[mode].child('show'))  # | include, | exclude, | begin
    if switch:
        found['if-switch'] = build(INTERFACE_COMMON, DUPLEX_SPEED, SWITCHPORT, more.SWITCHPORT)
        found['if-svi'] = build(INTERFACE_COMMON, IP_ADDRESS)
        found['vlan'] = build(VLAN)
        found['if-range'] = found['if-switch']
        return found
    routed = (INTERFACE_COMMON, IP_ADDRESS, more.INTERFACE, nat.INTERFACE, acl.INTERFACE,
              ospf.INTERFACE)
    port = routed + ((xe.PORT,) if xe_router else (DUPLEX_SPEED,))
    found['if-range'] = build(*port)
    found['if-router'] = build(*port, xe.SERVICE) if xe_router else found['if-range']
    found['subif'] = build(*routed, SUBINTERFACE)
    found['if-loopback'] = build(*routed)
    found['dhcp'] = build(dhcp.POOL, dhcp.POOL_MORE)
    found['router-ospf'] = build(ospf.ROUTER)
    if xe_router:
        found['srv'] = build(xe.SERVICE_INSTANCE)
        found['bdomain'] = build(xe.BRIDGE_DOMAIN)
        found['if-nve'] = build(INTERFACE_COMMON, xe.NVE)
        found['nve-vni'] = build(xe.NVE_VNI)
    return found
