"""Check the v2 code rules: short files and lines, one statement per line.

Run from the v2 folder: python tools/check_style.py
"""

from __future__ import annotations

import ast
import io
import sys
import tokenize
from pathlib import Path

MAX_LINE = 100
MAX_FILE = 400
FOLDERS = ('netlabs', 'tests', 'tools')
COMPOUND = (ast.If, ast.For, ast.While, ast.With, ast.FunctionDef, ast.AsyncFunctionDef,
            ast.ClassDef, ast.Try, ast.AsyncFor, ast.AsyncWith)


def problems(path: Path) -> list[str]:
    text = path.read_text(encoding='utf-8')
    lines = text.splitlines()
    found = []
    if len(lines) > MAX_FILE:
        found.append(f'{path}: {len(lines)} lines (at most {MAX_FILE})')
    for number, line in enumerate(lines, 1):
        if len(line) > MAX_LINE:
            found.append(f'{path}:{number}: {len(line)} characters (at most {MAX_LINE})')
        if line != line.rstrip() or '\t' in line:
            found.append(f'{path}:{number}: trailing space or tab')
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    for token in tokens:
        if token.type == tokenize.OP and token.string == ';':
            found.append(f'{path}:{token.start[0]}: two statements joined by ;')
    for node in ast.walk(ast.parse(text, str(path))):
        if isinstance(node, COMPOUND) and node.body and node.body[0].lineno == node.lineno:
            found.append(f'{path}:{node.lineno}: body on the same line as its header')
    return found


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    found = []
    for folder in FOLDERS:
        for path in sorted((root / folder).rglob('*.py')):
            found += problems(path.relative_to(root))
    for problem in found:
        print(problem)
    print(f'problems: {len(found)}')
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main())
