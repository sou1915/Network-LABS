"""The name commands of IOS (`ip host`, `ip name-server`, `ip domain name`, `show hosts`), as
`?` lists them.

The help texts come from real routers' `?`; docs/FIDELITY.md gives the sources, and the
values whose help no source showed (their text is left empty).
"""

from __future__ import annotations

NAME_SERVERS = 6  # "Domain server IP address (maximum of 6)"
HOST_ADDRESSES = 8  # what `ip host` takes on one line (not verified)


def _repeated(token: str, help_text: str, action: str, depth: int, times: int) -> str:
    """TIMES values, one after the other, each of which may end the command."""
    return '\n'.join(f'{"  " * level}{token}  {help_text}  -> {action}'
                     for level in range(depth, depth + times))


EXEC = '''
show
  hosts              IP domain-name, lookup style, nameservers, and host table
                     -> show_hosts
'''

CONFIG = '\n'.join([
    '''ip
  domain             IP DNS Resolver
    name             Define the default domain name
      WORD=name                                                      -> ip_domain_name
  domain-name        Define the default domain name
    WORD=name                                                        -> ip_domain_name
  host               Add an entry to the ip hostname table
    WORD=name
      <0-65535>      Default telnet port number
        ...                                                          -> not_simulated
      additional     Append addresses''',
    _repeated('A.B.C.D', 'Host IP address', 'ip_host_additional', 4, HOST_ADDRESSES),
    _repeated('A.B.C.D', 'Host IP address', 'ip_host', 3, HOST_ADDRESSES),
    '''      mx             Configure a MX record
        ...                                                          -> not_simulated
      ns             Configure an NS record
        ...                                                          -> not_simulated
  name-server        Specify address of name server to use''',
    _repeated('A.B.C.D', 'Domain server IP address (maximum of 6)', 'ip_name_server', 2,
              NAME_SERVERS),
    '''    ...                                                              -> not_simulated
no
  ip
    domain           IP DNS Resolver
      name           Define the default domain name                  -> no_ip_domain_name
        WORD=name                                                    -> no_ip_domain_name
    domain-name      Define the default domain name                  -> no_ip_domain_name
      WORD=name                                                      -> no_ip_domain_name
    host             Add an entry to the ip hostname table
      WORD=name                                                      -> no_ip_host
        ...                                                          -> no_ip_host
    name-server      Specify address of name server to use           -> no_ip_name_server''',
    _repeated('A.B.C.D', 'Domain server IP address (maximum of 6)', 'no_ip_name_server', 3,
              NAME_SERVERS),
])
