"""`show`: the configuration as FortiOS writes it, a table at a time.

    config firewall policy
        edit 1
            set name "LAN-to-WAN"
            set srcintf "port2"
            ...
        next
    end

Only the values that differ from the defaults are written; `show full-configuration`
writes them all.
"""

from __future__ import annotations

from .schema import TABLES, Entry, Table, is_default, written

ORDER = tuple(TABLES)  # the order the whole configuration is written in


def edit_line(table: Table, key) -> str:
    return f'edit {key}' if table.numbered else f'edit "{key}"'


def entry_lines(table: Table, entry: Entry, full: bool = False) -> list[str]:
    """The `set` lines of ENTRY."""
    lines = []
    for spec in table.fields:
        if spec.hidden:
            continue
        value = entry.get(table, spec.name)
        if value is None:
            continue
        if not full and (spec.name not in entry.values or is_default(spec, value)):
            continue
        if full and spec.kind in ('names', 'options', 'ports') and not value:
            continue
        lines.append(f'set {spec.name} {written(spec, value)}'.rstrip())
    return lines


def block(table: Table, entries: list[Entry], full: bool = False) -> list[str]:
    """config PATH ... end, with ENTRIES (for a single object, the one entry)."""
    lines = [f'config {table.path}']
    if table.single:
        lines += ['    ' + line for line in entry_lines(table, entries[0], full)]
    else:
        for entry in entries:
            lines.append('    ' + edit_line(table, entry.key))
            lines += ['        ' + line for line in entry_lines(table, entry, full)]
            lines.append('    next')
    lines.append('end')
    return lines


def table_lines(cmdb, table: Table, key=None, full: bool = False) -> list[str]:
    """The configuration of TABLE (only entry KEY when given)."""
    if table.single:
        return block(table, [cmdb.singles[table.path]], full)
    rows = cmdb.tables[table.path]
    if key is not None:
        return block(table, [rows[key]], full)
    return block(table, list(rows.values()), full)


def everything(cmdb, full: bool = False) -> list[str]:
    """`show`: every table, in order."""
    lines: list[str] = []
    for path in ORDER:
        lines += table_lines(cmdb, TABLES[path], full=full)
    return lines
