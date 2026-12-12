"""Command trees of what an IOS XE router (the CSR1000V) adds: its ports' own lines, service
instances, bridge domains and nve interfaces (VXLAN), and loopbacks on every router.

The help texts of these commands are not checked against a real device yet: docs/FIDELITY.md
lists them.
"""

from __future__ import annotations

EXEC = '''
show
  bridge-domain      Bridge-domain information                       -> show_bridge_domain
    <1-16000>=domain  Bridge-domain ID                               -> show_bridge_domain
  nve                Show NVE information
    interface        Show NVE interface information
      INTERFACE=name                                                 -> show_nve_interface
    peers            Show NVE peers                                  -> show_nve_peers
    vni              Show NVE VNI                                    -> show_nve_vni
'''

CONFIG = '''
bridge-domain        Bridge-domain configuration
  <1-16000>=domain   Bridge-domain ID                                -> bridge_domain
no
  bridge-domain      Bridge-domain configuration
    <1-16000>=domain  Bridge-domain ID                               -> no_bridge_domain
'''

PORT = '''
duplex               Configure duplex operation.
  ...                                                                -> not_simulated
mop                  DEC MOP server commands
  enabled            Enable MOP for interface                        -> not_simulated
  sysid              Send out periodic ID messages                   -> not_simulated
negotiation          Select Autonegotiation mode
  auto               Enable link autonegotiation                     -> negotiation_auto
no
  duplex             Configure duplex operation.                     -> not_simulated
  mop                DEC MOP server commands
    enabled          Enable MOP for interface                        -> mop_default
    sysid            Send out periodic ID messages                   -> mop_default
  negotiation        Select Autonegotiation mode
    auto             Enable link autonegotiation                     -> not_simulated
  speed              Configure speed operation.                      -> not_simulated
speed                Configure speed operation.
  ...                                                                -> not_simulated
'''

SERVICE = '''
no
  service            Interface specific service commands
    instance         Ethernet service instance
      <1-8000>=number  Service instance ID
        ethernet     Ethernet service instance                       -> no_service_instance
service              Interface specific service commands
  instance           Ethernet service instance
    <1-8000>=number  Service instance ID
      ethernet       Ethernet service instance                       -> service_instance
'''

SERVICE_INSTANCE = '''
encapsulation        Configure ethernet frame match criteria
  dot1q              IEEE 802.1Q encapsulation
    <1-4094>=vlan    VLAN id                                         -> efp_encapsulation
  untagged           Untagged encapsulation                          -> efp_encapsulation
exit                 Exit from ETHERNET EFP configuration mode       -> exit_up
no                   Negate a command or set its defaults
  encapsulation      Configure ethernet frame match criteria         -> no_efp_encapsulation
  rewrite            Configure ethernet rewrite criteria
    ingress          Configure ingress rewrite
      tag            Configure ingress tag rewrite                   -> no_rewrite
rewrite              Configure ethernet rewrite criteria
  ingress            Configure ingress rewrite
    tag              Configure ingress tag rewrite
      pop            Pop the tag
        1            Pop the outermost tag
          symmetric  Tag egress packets as specified in encapsulation  -> rewrite_pop
'''

BRIDGE_DOMAIN = '''
exit                 Exit from bridge-domain configuration mode      -> exit_mode
member               bridge-domain member
  INTERFACE=port
    service-instance  ethernet service instance
      <1-8000>=number  service instance ID                           -> bd_member_service
  vni                VxLAN Network Identifier
    <4096-16777215>=vni  VNI number                                  -> bd_member_vni
no                   Negate a command or set its defaults
  member             bridge-domain member
    INTERFACE=port
      service-instance  ethernet service instance
        <1-8000>=number  service instance ID                         -> no_bd_member_service
    vni              VxLAN Network Identifier
      <4096-16777215>=vni  VNI number                                -> no_bd_member_vni
'''

NVE = '''
member               Configure VNI information
  vni                Configure VNI information
    <4096-16777215>=vni  VNI number                                  -> nve_member_vni
no
  ip                 Interface Internet Protocol config commands
    address          Set the IP address of an interface              -> nve_no_ip_address
  member             Configure VNI information
    vni              Configure VNI information
      <4096-16777215>=vni  VNI number                                -> no_nve_member_vni
  mop                DEC MOP server commands
    enabled          Enable MOP for interface                        -> mop_default
    sysid            Send out periodic ID messages                   -> mop_default
  source-interface   Specify the source interface                    -> no_source_interface
source-interface     Specify the source interface
  INTERFACE=source                                                   -> source_interface
'''

NVE_VNI = '''
exit                 Exit from VNI configuration mode                -> exit_up
ingress-replication  Unicast ingress replication
  A.B.C.D=peer       Remote VTEP IP address                          -> ingress_replication
no                   Negate a command or set its defaults
  ingress-replication  Unicast ingress replication
    A.B.C.D=peer     Remote VTEP IP address                          -> no_ingress_replication
'''
