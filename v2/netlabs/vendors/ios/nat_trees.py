"""NAT on an IOS router, as `?` lists it.

The help texts come from Cisco's IOS-XE NAT YANG model, real routers' `?` and Packet Tracer;
docs/FIDELITY.md gives the sources and the ones not checked yet.
"""

from __future__ import annotations


def _mapping(action: str) -> str:
    """What follows `list N`: the global addresses of a dynamic rule."""
    return f'''interface  Specify interface for global address
  INTERFACE=interface  -> {action}
    overload  Overload an address translation  -> {action}
pool  Name pool of global addresses
  WORD=pool  Pool name for global addresses  -> {action}
    overload  Overload an address translation  -> {action}'''


def _indent(text: str, depth: int) -> str:
    return '\n'.join('  ' * depth + line for line in text.splitlines())


def _nat(negated: bool) -> str:
    """`ip nat …` in global configuration, or its `no` form."""
    no = 'no_' if negated else ''
    # `no ip nat pool NAME` needs no more words; IOS also takes the start and end addresses
    partial = f'  -> {no}ip_nat_pool' if negated else ''
    return f'''nat  NAT configuration commands
  inside  Inside address translation
    source  Source address translation
      list  Specify access list describing local addresses
        <1-2699>=acl  Access list number for local addresses
{_indent(_mapping(no + 'ip_nat_source_list'), 5)}
        WORD=acl  Access list name for local addresses
{_indent(_mapping(no + 'ip_nat_source_list'), 5)}
      static  Specify static local->global mapping
        A.B.C.D=local  Inside local IP address
          A.B.C.D=outer  Inside global IP address  -> {no}ip_nat_source_static
            ...  -> not_simulated
          ...  -> not_simulated
        tcp  Transmission Control Protocol
          ...  -> not_simulated
        udp  User Datagram Protocol
          ...  -> not_simulated
        ...  -> not_simulated
      ...  -> not_simulated
    destination  Destination address translation
      ...  -> not_simulated
  outside  Outside address translation
    ...  -> not_simulated
  pool  Define pool of addresses
    WORD=name  Pool name{partial}
      A.B.C.D=start  Start IP address{partial}
        A.B.C.D=end  End IP address{partial}
          netmask  Specify the network mask
            A.B.C.D=mask  Network mask  -> {no}ip_nat_pool
          prefix-length  Specify the prefix length
            <1-32>=prefix  Prefix length  -> {no}ip_nat_pool
  ...  -> not_simulated'''


CONFIG = f'''
ip
{_indent(_nat(False), 1)}
no
  ip
{_indent(_nat(True), 2)}
'''

INTERFACE = '''
ip
  nat                NAT interface commands
    inside           Inside interface for address translation        -> ip_nat_inside
    outside          Outside interface for address translation       -> ip_nat_outside
    enable           Enable Address Translation (NVI)                -> not_simulated
  virtual-reassembly  Virtual Reassembly                             -> ip_virtual_reassembly
    in               Enable virtual reassembly on input traffic      -> ip_virtual_reassembly
    ...                                                              -> not_simulated
no
  ip
    nat              NAT interface commands
      inside         Inside interface for address translation        -> no_ip_nat
      outside        Outside interface for address translation       -> no_ip_nat
      enable         Enable Address Translation (NVI)                -> not_simulated
    virtual-reassembly  Virtual Reassembly                           -> no_ip_virtual_reassembly
      in             Enable virtual reassembly on input traffic      -> no_ip_virtual_reassembly
      ...                                                            -> not_simulated
'''

EXEC = '''
show
  ip
    nat              IP NAT information
      statistics     Translation statistics                          -> not_simulated
      translations   Translation entries                             -> show_ip_nat_translations
        verbose      Show extra information                          -> not_simulated
        ...                                                          -> not_simulated
      ...                                                            -> not_simulated
'''

PRIVILEGED = '''
clear
  ip
    nat              Clear NAT
      translation    Clear dynamic translation
        *            Delete all dynamic translations                 -> clear_ip_nat_translation
        ...                                                          -> not_simulated
      ...                                                            -> not_simulated
'''
