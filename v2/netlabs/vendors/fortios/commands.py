"""The commands typed at the top prompt besides config and exit: show, get, execute,
diagnose."""

from __future__ import annotations

from ...cli.grammar import is_number
from ...cli.reply import Reply, fail
from .schema import TABLES
from .show import everything, table_lines
from .text import LAB, TEXTS
from .words import expand, parse_error, value_error


def run(session, command: str, words: list[str]) -> Reply:
    if command == 'show':
        return show(session, words)
    if command == 'get':
        from .get import run as get
        return get(session, words)
    if command == 'execute':
        from .execute import run as execute
        return execute(session, words)
    from .diagnose import run as diagnose
    return diagnose(session, words)


def show(session, words: list[str]) -> Reply:
    """show [full-configuration] [TABLE [ENTRY]]."""
    full = bool(words) and expand(words[0], ('full-configuration',)) is not None
    if full:
        words = words[1:]
    cmdb = session.cmdb
    if not words:
        return Reply('\n'.join(everything(cmdb, full)))
    table, rest = path_and_rest(words)
    if table is None:
        missing = unsimulated('show', words)
        if missing is not None:
            return missing
        return parse_error(words[len(rest) - 1] if rest else words[-1])
    if len(rest) > 1:
        return parse_error(rest[1])
    key = None
    if rest:
        if table.single:
            return parse_error(rest[0])
        key = int(rest[0]) if table.numbered and is_number(rest[0]) else rest[0]
        if key not in cmdb.tables[table.path]:
            return value_error(rest[0], missing=True)
    return Reply('\n'.join(table_lines(cmdb, table, key, full)))


def path_and_rest(words: list[str]):
    """The table the first WORDS name (the longest that does), and the words after it."""
    for count in range(min(len(words), 3), 0, -1):
        table = named(words[:count])
        if table is not None:
            return table, words[count:]
    return None, words


def named(words: list[str]):
    candidates = list(TABLES.values())
    for index, word in enumerate(words):
        names = {t.path.split()[index] for t in candidates if len(t.path.split()) > index}
        chosen = expand(word, names)
        if chosen is None:
            return None
        candidates = [t for t in candidates if len(t.path.split()) > index
                      and t.path.split()[index] == chosen]
    whole = [t for t in candidates if len(t.path.split()) == len(words)]
    return whole[0] if len(whole) == 1 else None


def unsimulated(verb: str, words: list[str]) -> Reply | None:
    """`config firewall vip`, a real path the lab does not simulate: the lab says so."""
    from .paths import real_path
    path = real_path(words)
    if path is None:
        return None
    return lab(TEXTS['real-path'].format(verb=verb, path=path))


def lab(text: str) -> Reply:
    """What FortiOS would do that the lab does not: said plainly."""
    return fail(LAB + text)
