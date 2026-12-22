"""Print where a program crashed on macOS, from the reports the system writes: the CI's log
otherwise says only « Segmentation fault ».

    python tools/mac_crash.py [seconds to wait for a report]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

FOLDERS = (Path.home() / 'Library/Logs/DiagnosticReports',
           Path('/Library/Logs/DiagnosticReports'))
DEEPEST = 60  # frames shown


def reports() -> list[Path]:
    return [path for folder in FOLDERS if folder.is_dir()
            for path in sorted(folder.glob('*ython*.ips'))]


def describe(path: Path) -> str:
    """The faulting thread's calls. A report is one line of JSON, then a JSON document."""
    report = json.loads(path.read_text(encoding='utf-8').split('\n', 1)[1])
    images = report.get('usedImages', [])
    lines = [path.name, str(report.get('exception')), str(report.get('asi', ''))]
    for frame in report['threads'][report.get('faultingThread', 0)]['frames'][:DEEPEST]:
        image = images[frame['imageIndex']].get('name', '?')
        name = frame.get('symbol', hex(frame['imageOffset']))
        lines.append(f'  {image:28} {name} + {frame.get("symbolLocation", 0)}')
    return '\n'.join(lines)


def main() -> None:
    deadline = time.monotonic() + (float(sys.argv[1]) if len(sys.argv) > 1 else 0)
    while not reports() and time.monotonic() < deadline:
        time.sleep(1)
    time.sleep(2)  # the end of the last one
    for path in reports()[-3:]:
        print(describe(path), end='\n\n')
    if not reports():
        print('no crash report')


if __name__ == '__main__':
    main()
