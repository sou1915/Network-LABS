"""Real probes through the system's own `ping` program, on Linux or macOS, when no socket can
be opened: the program has the rights the lab lacks. Its output, in the C locale, says what
came back."""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
import time
from ipaddress import IPv4Address

from .probes import ERROR, EXCEEDED, REPLY, TIMEOUT, UNREACHABLE, Answer, Prober

REPLY_LINE = re.compile(r'bytes from (\d+\.\d+\.\d+\.\d+): icmp_seq=\d+ ttl=(\d+)'
                        r'(?: time=([\d.]+) ms)?')  # no time with fewer than 16 bytes of data
ERROR_LINE = re.compile(r'(?:From|bytes from) (\d+\.\d+\.\d+\.\d+):?(?: icmp_seq=\d+)? '
                        r'(Time to live exceeded|Destination (\w+) Unreachable)')
CODES = {'Net': 0, 'Host': 1, 'Protocol': 2, 'Port': 3}


class PingCommand(Prober):
    name = 'commande ping'

    def missing(self) -> str | None:
        if sys.platform == 'win32':
            return 'Linux ou macOS seulement'
        if shutil.which('ping') is None:
            return 'programme ping introuvable'
        try:  # it may lack the rights too: one ping to this computer itself tells
            run = subprocess.run(['ping', '-n', '-c', '1', '127.0.0.1'], capture_output=True,
                                 text=True, timeout=3, env={**os.environ, 'LC_ALL': 'C'})
        except (OSError, subprocess.TimeoutExpired) as error:
            return str(error)
        if run.returncode != 0:
            lines = (run.stderr or run.stdout).strip().splitlines()
            return lines[-1] if lines else f'ping : code {run.returncode}'
        return None

    def echo(self, dst, ttl, size, timeout) -> Answer:
        seconds = str(max(1, math.ceil(timeout)))
        if sys.platform == 'darwin':
            words = ['-m', str(ttl), '-t', seconds]
        else:
            words = ['-t', str(ttl), '-W', seconds]
        command = ['ping', '-n', '-c', '1', '-s', str(size), *words, str(dst)]
        start = time.perf_counter()
        try:
            run = subprocess.run(command, capture_output=True, text=True, timeout=timeout + 2,
                                 env={**os.environ, 'LC_ALL': 'C'})
        except (OSError, subprocess.TimeoutExpired) as error:
            return Answer(ERROR, reason=str(error))
        return read_output(run.stdout, time.perf_counter() - start)


def read_output(text: str, elapsed: float) -> Answer:
    """What one `ping -c 1` printed: a reply (its own time), or an error from a router (then
    the time the program took, the best the lab knows)."""
    found = REPLY_LINE.search(text)
    if found:
        rtt = float(found[3]) / 1000 if found[3] else elapsed
        return Answer(REPLY, IPv4Address(found[1]), rtt, int(found[2]))
    found = ERROR_LINE.search(text)
    if found is None:
        return Answer(TIMEOUT)
    if found[2].startswith('Time'):
        return Answer(EXCEEDED, IPv4Address(found[1]), elapsed)
    return Answer(UNREACHABLE, IPv4Address(found[1]), elapsed, code=CODES.get(found[3], 1))
