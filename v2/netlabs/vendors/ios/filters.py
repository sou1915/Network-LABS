"""IOS output modifiers after a show command: `| include`, `| exclude`, `| begin` and `| count`.

trees.py adds them under every show command. The other modifiers (`| section`, `| redirect`…)
are `...`: the lab says it does not simulate them.
"""

from __future__ import annotations

import re

from ...cli.grammar import Node, build
from ...cli.reply import Reply, fail
from .handlers import command
from .text import lab_line

PIPE = '|'
MODIFIERS = '''
|                    Output modifiers
  ...                                                                -> not_simulated
  begin              Begin with the line that matches
    LINE=pattern     Regular Expression                              -> output_filter
  count              Count number of lines which match regexp
    LINE=pattern     Regular Expression                              -> output_filter
  exclude            Exclude lines that match
    LINE=pattern     Regular Expression                              -> output_filter
  include            Include lines that match
    LINE=pattern     Regular Expression                              -> output_filter
'''


def add_modifiers(node: Node) -> None:
    """The modifiers under NODE and every command below it."""
    for child in node.children:
        if child.is_keyword and child.token != PIPE:
            add_modifiers(child)
    if node.action is not None and node.child(PIPE) is None:
        node.children.append(build(MODIFIERS).child(PIPE))


@command
def output_filter(session, parsed):
    """The command before `|`, run, then its lines kept or dropped by the pattern."""
    at = parsed.words.index(PIPE)
    reply = session.run_exec(parsed.line[:parsed.starts[at]])
    if reply.failed:
        return reply
    pattern = parsed.args['pattern']
    try:
        regex = re.compile(pattern)
    except re.error:
        return fail(lab_line('bad_pattern', pattern=pattern))
    lines = reply.text.split('\n')
    modifier = parsed.words[at + 1]
    if modifier == 'count':
        found = sum(1 for line in lines if regex.search(line))
        return Reply(f'Number of lines which match regexp = {found}')
    if modifier == 'begin':
        first = next((n for n, line in enumerate(lines) if regex.search(line)), len(lines))
        return Reply('\n'.join(lines[first:]))
    keep = modifier == 'include'
    return Reply('\n'.join(line for line in lines if bool(regex.search(line)) == keep))
