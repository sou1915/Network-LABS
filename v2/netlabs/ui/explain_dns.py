"""DNS messages in words: the Info line of a capture, and their fields one per line."""

from __future__ import annotations

from ..net import dns

RCODES = {dns.NO_ERROR: 'pas d’erreur', dns.FORMAT_ERROR: 'question mal formée',
          dns.SERVER_FAILURE: 'échec du serveur', dns.NAME_ERROR: 'nom inexistant',
          dns.NOT_IMPLEMENTED: 'non pris en charge', dns.REFUSED: 'refusée'}


def kind(number: int) -> str:
    return dns.TYPE_NAMES.get(number, f'type {number}')


def summary(message: dns.Dns, route: str) -> str:
    """« Requête DNS 0x1a2b A google.com » or « Réponse DNS 0x1a2b A google.com : … »."""
    asked = ' '.join(f'{kind(q.type)} {q.name}' for q in message.questions)
    if not message.is_response:
        return f'Requête DNS 0x{message.ident:04x} {asked} ({route})'
    if message.rcode != dns.NO_ERROR:
        error = RCODES.get(message.rcode, f'code {message.rcode}')
        return f'Réponse DNS 0x{message.ident:04x} {asked} : {error} ({route})'
    found = ', '.join(_value(record) for record in message.answers) or 'aucune donnée'
    return f'Réponse DNS 0x{message.ident:04x} {asked} : {found} ({route})'


def _value(record: dns.Record) -> str:
    if isinstance(record.data, bytes):
        return f'{kind(record.type)} ({len(record.data)} octets)'
    return f'{kind(record.type)} {record.data}'


def details(message: dns.Dns) -> list[str]:
    flags = message.flags
    lines = ['DNS', f'  Identifiant : 0x{message.ident:04x}',
             f'  Message : {"réponse" if message.is_response else "requête"}',
             f'  Récursion demandée : {_yes(flags & dns.RECURSION_DESIRED)}']
    if message.is_response:
        lines += [f'  Réponse d’autorité : {_yes(flags & dns.AUTHORITATIVE)}',
                  f'  Récursion possible : {_yes(flags & dns.RECURSION_AVAILABLE)}',
                  f'  Code de réponse : {message.rcode} '
                  f'({RCODES.get(message.rcode, "inconnu")})']
    lines += [f'  Question : {q.name} {kind(q.type)}' for q in message.questions]
    for title, records in (('Réponse', message.answers), ('Autorité', message.authority),
                           ('Additionnel', message.additional)):
        lines += [f'  {title} : {record.name or "<racine>"} {_value(record)}, '
                  f'TTL {record.ttl} s' for record in records if record.type != dns.OPT]
    return lines


def _yes(value: int) -> str:
    return 'oui' if value else 'non'
