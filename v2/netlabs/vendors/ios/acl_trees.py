"""IP access lists on an IOS router, as `?` lists them: standard lists, `show access-lists`,
and `ip access-group` on an interface (extended lists are in acl_ext_trees.py).

The help texts come from real routers' `?`, Packet Tracer and Quagga (which copies IOS's);
docs/FIDELITY.md gives the sources.
"""

from __future__ import annotations

# The other kinds of lists `access-list ?` offers (help texts of a real IOS 15 router).
OTHER_LISTS = (
    ('<1100-1199>', 'Extended 48-bit MAC address access list'),
    ('<200-299>', 'Protocol type-code access list'),
    ('<700-799>', '48-bit MAC address access list'),
)
STANDARD = (('<1-99>', 'IP standard access list'),
            ('<1300-1999>', 'IP standard access list (expanded range)'))
OTHER_WORDS = (('compiled', 'Enable IP access-list compilation'),
               ('dynamic-extended', 'Extend the dynamic ACL absolute timer'),
               ('rate-limit', 'Simple rate-limit specific access list'))


def _entry(action: str, remark: str) -> list[str]:
    """deny | permit | remark after `access-list N`, two spaces deeper than the number."""
    lines = []
    for keyword, text in (('deny', 'Specify packets to reject'),
                          ('permit', 'Specify packets to forward')):
        lines += [
            f'{keyword}  {text}',
            f'  A.B.C.D=address  Address to match  -> {action}',
            f'    A.B.C.D=wildcard  Wildcard bits  -> {action}',
            '      log  Log matches against this entry  -> not_simulated',
            '    log  Log matches against this entry  -> not_simulated',
            f'  any  Any source host  -> {action}',
            '    log  Log matches against this entry  -> not_simulated',
            '  host  A single host address',
            f'    A.B.C.D=host  Address to match  -> {action}',
            '      log  Log matches against this entry  -> not_simulated',
        ]
    return lines + ['remark  Access list entry comment',
                    f'  LINE=text  Comment up to 100 characters  -> {remark}']


def _lists(action: str, remark: str, negated: bool) -> str:
    """The children of `access-list` (NEGATED: of `no access-list`)."""
    whole = f'  -> {action}' if negated else ''  # `no access-list 10` deletes list 10
    other = '  -> not_simulated' if negated else ''
    lines = []
    for token, text in STANDARD:
        lines.append(f'{token}=number  {text}{whole}')
        lines += ['  ' + line for line in _entry(action, remark)]
    for token, text in OTHER_LISTS:
        lines += [f'{token}  {text}{other}', '  ...  -> not_simulated']
    for token, text in OTHER_WORDS:
        lines += [f'{token}  {text}  -> not_simulated', '  ...  -> not_simulated']
    return '\n'.join(lines)


def _indent(text: str, depth: int) -> str:
    return '\n'.join('  ' * depth + line for line in text.splitlines())


CONFIG = f'''
access-list          Add an access list entry
{_indent(_lists('access_list', 'access_list_remark', False), 1)}
no
  access-list        Add an access list entry
{_indent(_lists('no_access_list', 'not_simulated', True), 2)}
'''

EXEC = '''
show
  access-lists       List access lists                               -> show_access_lists
    <1-2699>=number  ACL number                                      -> show_access_lists
    WORD=name        ACL name                                        -> show_access_lists
    ...                                                              -> not_simulated
  ip
    access-lists     List IP access lists                            -> show_access_lists
      <1-2699>=number  ACL number                                    -> show_access_lists
      WORD=name      ACL name                                        -> show_access_lists
      ...                                                            -> not_simulated
'''

PRIVILEGED = '''
clear
  access-list        Clear access list statistical information
    counters         Clear access list counters                      -> clear_access_list_counters
      <1-2699>=number  Access list number                            -> clear_access_list_counters
      WORD=name      Access list name                                -> clear_access_list_counters
'''

# On an interface: `no ip access-group in` takes no list, as a real IOS 15.4 router does.
_GROUPS = (('<1-199>=list', 'IP access list (standard or extended)'),
           ('<1300-2699>=list', 'IP expanded access list (standard or extended)'),
           ('WORD=list', 'Access-list name'))


def _group(action: str, negated: bool) -> str:
    directions = [f'in=direction  inbound packets  -> {action}',
                  f'out=direction  outbound packets  -> {action}']
    lines = []
    for token, text in _GROUPS:
        lines += [f'{token}  {text}'] + ['  ' + line for line in directions]
    return '\n'.join(lines + (directions if negated else []))


INTERFACE = f'''
ip
  access-group       Specify access control for packets
{_indent(_group('ip_access_group', False), 2)}
no
  ip
    access-group     Specify access control for packets
{_indent(_group('no_ip_access_group', True), 3)}
'''
