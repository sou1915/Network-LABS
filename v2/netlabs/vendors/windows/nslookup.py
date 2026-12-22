"""nslookup as Windows runs it: `nslookup NAME` or `nslookup ADDRESS`, with the card's first
DNS server or the one typed after.

nslookup first asks the server's own name (a PTR question, one try): « UnKnown » when it has
none. Then it asks NAME: type A then type AAAA, two tries each, or the PTR of ADDRESS, one
try; each try waits 2 seconds. Windows' DNS cache is not used. The layouts come from real
outputs (docs/FIDELITY.md). Interactive mode and options are not simulated.
"""

from __future__ import annotations

from ipaddress import IPv4Address

from ...cli.grammar import is_ipv4
from ...cli.job import Lines
from ...cli.reply import Reply
from ...devices.resolver import Lookup, answer_of
from ...engine.scheduler import SECOND
from ...net.dns import AAAA, NAME_ERROR, NO_ERROR, PTR, A, can_ask, reverse_name
from . import names
from .commands import lab
from .text import lab_line

TIMEOUT = 2 * SECOND  # « timeout was 2 seconds. »
TIMED_OUT = ('DNS request timed out.', '    timeout was 2 seconds.')  # English in both
UNKNOWN = 'UnKnown'  # a server with no name
CONTINUATION = ' ' * 10  # under the first address or alias
TEXTS = {
    'fr': {
        'server': 'Serveur :   {name}',
        'non_authoritative': 'Réponse ne faisant pas autorité :',
        'name': 'Nom :    {name}',
        'not_found': '*** {server} ne parvient pas à trouver {name} : Non-existent domain',
        'no_response': '*** {server} ne parvient pas à trouver {name} : No response from '
                       'server',
        'timed_out': '*** Le délai de la requête sur {server} est dépassé.',
    },
    'en': {
        'server': 'Server:  {name}',
        'non_authoritative': 'Non-authoritative answer:',
        'name': 'Name:    {name}',
        'not_found': "*** {server} can't find {name}: Non-existent domain",
        'no_response': "*** {server} can't find {name}: No response from server",
        'timed_out': '*** Request to {server} timed-out',
    },
}
RCODES = {1: 'FORMERR', 2: 'SERVFAIL', 4: 'NOTIMP', 5: 'REFUSED'}


def nslookup(session, args):
    if not args or len(args) > 2 or any(arg[:1] == '-' for arg in args):
        return lab('nslookup')
    asked = names.asked_name(session.device, args[0]) or args[0]
    if not can_ask(asked):
        return lab('dns_name', name=asked)
    if len(args) == 2:
        if not is_ipv4(args[1]):
            return lab('nslookup_server', word=args[1])
        server = IPv4Address(args[1])
    else:
        known = names.servers(session.device)
        if not known:
            return lab('nslookup_no_server')
        server = known[0]
    asking = _Asking(session, server, args[0])
    asking.start()
    return Reply('', asking.out.job)


class _Asking:
    """One run of nslookup: the server's name, then the question, printed as they end."""

    def __init__(self, session, server: IPv4Address, target: str) -> None:
        self.session = session
        self.text = TEXTS[session.language]
        self.server = server
        self.target = target
        self.server_name = UNKNOWN
        self.out = Lines()
        self.current: Lookup | None = None
        self.results: list = []
        self.asked = target
        self.single = False  # a name with no dot: two tries of type A only
        self.out.job.stop = self._stop

    def start(self) -> None:
        self._ask(reverse_name(self.server), PTR, 1, self._named)

    def _ask(self, name: str, kind: int, tries: int, then) -> None:
        self.current = Lookup(self.session.device.stack, self.server, name, kind,
                              (TIMEOUT,) * tries, on_timeout=self._timed_out, on_done=then)
        self.current.start()

    def _timed_out(self, index: int) -> None:
        for line in TIMED_OUT:
            self.out.put(line)

    def _stop(self) -> None:
        if self.current is not None:
            self.current.abort()
        self.out.put('^C')
        self.out.job.finish()

    def _end(self, *lines: str) -> None:
        for line in lines:
            self.out.put(line)
        self.out.put('')
        self.out.job.finish()

    def _named(self, result) -> None:
        if result.outcome == 'no-route':
            self._end(lab_line('no_route', target=self.server))
            return
        ptr = _records(result, PTR)
        if ptr:
            self.server_name = ptr[0].rstrip('.')
        self.out.put(self.text['server'].format(name=self.server_name))
        self.out.put(f'Address:  {self.server}')
        self.out.put('')
        if is_ipv4(self.target):
            self._ask(reverse_name(IPv4Address(self.target)), PTR, 1, self._reversed)
            return
        self.asked = names.asked_name(self.session.device, self.target) or self.target
        self.single = '.' not in self.target.rstrip('.')
        self._ask(self.asked, A, 2, self._a_answered)

    def _failed(self, result, name: str) -> bool:
        """Ends the run when RESULT gave nothing to show: a timeout, an unknown name, or an
        error code."""
        if result.outcome != 'answer':
            key = 'no_response' if self.single else 'timed_out'
            self._end(self.text[key].format(server=self.server_name, name=name))
            return True
        rcode = result.message.rcode
        if rcode == NAME_ERROR:
            self._end(self.text['not_found'].format(server=self.server_name, name=name))
            return True
        if rcode != NO_ERROR:
            code = RCODES.get(rcode, str(rcode))
            self._end(lab_line('nslookup_rcode', server=self.server, code=code))
            return True
        return False

    def _reversed(self, result) -> None:
        if self._failed(result, self.target):
            return
        found = _records(result, PTR)
        if not found:
            self._end(lab_line('nslookup_empty', name=self.target))
            return
        name = self.text['name'].format(name=found[0].rstrip('.'))
        self._end(name, f'Address:  {self.target}')

    def _a_answered(self, result) -> None:
        if result.outcome != 'answer' and self.single:
            self._failed(result, self.target)
            return
        if result.outcome == 'answer' and self._failed(result, self.target):
            return
        self.results.append(result)
        if self.single:
            self._show()
            return
        self._ask(self.asked, AAAA, 2, self._aaaa_answered)

    def _aaaa_answered(self, result) -> None:
        self.results.append(result)
        answered = [r for r in self.results if r.outcome == 'answer']
        if not answered:
            self._failed(result, self.target)
            return
        self._show()

    def _show(self) -> None:
        canonical, aliases, addresses = self.asked, [], {A: [], AAAA: []}
        authoritative = True
        for result in self.results:
            if result.outcome != 'answer' or result.message.rcode != NO_ERROR:
                continue
            kind = result.message.questions[0].type
            name, found, chain, _ = answer_of(result.message, self.asked, kind)
            if found:
                canonical, aliases = name, chain
            addresses[kind] += found
            authoritative = authoritative and result.message.authoritative
        shown = [str(address) for address in addresses[AAAA] + addresses[A]]
        if not shown:
            self._end(lab_line('nslookup_empty', name=self.target))
            return
        lines = [] if authoritative else [self.text['non_authoritative']]
        lines.append(self.text['name'].format(name=canonical.rstrip('.')))
        lines += _listed('Address:  ' if len(shown) == 1 else 'Addresses:  ', shown)
        if aliases:
            lines += _listed('Aliases:  ', [alias.rstrip('.') for alias in aliases])
        self._end(*lines)


def _records(result, kind: int) -> list:
    if result.outcome != 'answer':
        return []
    return [record.data for record in result.message.answers if record.type == kind]


def _listed(label: str, values: list[str]) -> list[str]:
    """The first value after LABEL, the others under it."""
    return [label + values[0]] + [CONTINUATION + value for value in values[1:]]
