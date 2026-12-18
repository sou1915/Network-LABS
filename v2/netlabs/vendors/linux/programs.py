"""The commands a line can run, and the small ones: hostname, whoami, clear, history, exit.

NOT_SIMULATED: commands a fresh Ubuntu Server 24.04 has (its packages read in Ubuntu's
cloud image manifest: coreutils, procps, iproute2, bind9-dnsutils, curl, openssh-client,
telnet, tcpdump...) that the lab does not simulate. bash's own commands (BUILTINS) and
/etc/skel/.bashrc's aliases are not programs: sudo does not find them.
"""

from __future__ import annotations

from ...cli.reply import Reply, fail
from . import ip, ping, tracepath
from .text import NOT_INSTALLED, lab_line

BUILTINS = frozenset('''
    . : [ alias bg bind break builtin caller cd command compgen complete compopt continue
    declare dirs disown echo enable eval exec exit export false fc fg getopts hash help
    history jobs kill let local logout mapfile popd printf pushd pwd read readarray readonly
    return set shift shopt source suspend test times trap true type typeset ulimit umask
    unalias unset wait
'''.split())  # bash 5.2's `compgen -b`
ALIASES = frozenset(('ll', 'la', 'l'))  # /etc/skel/.bashrc
# the ones /usr/bin has too
PROGRAMS_TOO = frozenset(('[', 'echo', 'false', 'kill', 'printf', 'pwd', 'test', 'true'))
SHELL_ONLY = (BUILTINS - PROGRAMS_TOO) | ALIASES
NOT_SIMULATED = frozenset('''
    apt apt-get awk bridge cat chmod chown cp curl date df dig dmesg dpkg du ethtool file
    find free ftp git grep gzip head host hostnamectl htop iptables journalctl kill killall
    less ln loginctl ls lsblk lsof man mkdir more mount mtr mv nano nc netplan networkctl nft
    nslookup passwd poweroff ps pwd reboot resolvectl rm rmdir rsync scp screen sed sftp ss
    ssh shutdown sleep sort su sysctl systemctl tail tar tc tcpdump tee telnet timedatectl
    tmux top touch ufw uname uptime vi vim w watch wc wget who xargs
'''.split()) | (BUILTINS - {'exit', 'logout', 'history'}) | ALIASES
SUDO_USAGE = '''usage: sudo -h | -K | -k | -V
usage: sudo -v [-ABkNnS] [-g group] [-h host] [-p prompt] [-u user]
usage: sudo -l [-ABkNnS] [-g group] [-h host] [-p prompt] [-U user]
            [-u user] [command [arg ...]]
usage: sudo [-ABbEHkNnPS] [-r role] [-t type] [-C num] [-D directory]
            [-g group] [-h host] [-p prompt] [-R directory] [-T timeout]
            [-u user] [VAR=value] [-i | -s] [command [arg ...]]
usage: sudo -e [-ABkNnS] [-r role] [-t type] [-C num] [-D directory]
            [-g group] [-h host] [-p prompt] [-R directory] [-T timeout]
            [-u user] file ...'''


def similar(word: str) -> list[str]:
    """The commands the lab knows that command-not-found offers for WORD, a word of 3 letters
    or more: one letter away from it (dropped, added, changed, or two side by side swapped).
    Its database has every command of Ubuntu's archive; the lab knows only these."""
    if len(word) < 3:
        return []
    return sorted(name for name in COMMANDS if _one_away(word, name))


def _one_away(word: str, name: str) -> bool:
    if len(word) == len(name):
        diff = [i for i, (a, b) in enumerate(zip(word, name)) if a != b]
        if len(diff) == 2 and diff[1] == diff[0] + 1:
            first, second = diff
            return word[first] == name[second] and word[second] == name[first]
        return len(diff) == 1
    short, long = sorted((word, name), key=len)
    return len(long) == len(short) + 1 and any(
        long[:i] + long[i + 1:] == short for i in range(len(long)))


def hostname(session, args: list[str]) -> Reply:
    device = session.device
    if not args:
        return Reply(device.hostname + '\n')
    if args == ['-I']:
        return Reply(''.join(f'{address.interface.ip} ' for address in device.addresses) + '\n')
    if args[0].startswith('-') or len(args) > 1:
        return fail(lab_line('hostname_option', word=args[0]) + '\n')
    if not session.root:
        return fail('hostname: you must be root to change the host name\n')
    return fail(lab_line('hostname_change') + '\n')


def whoami(session, args: list[str]) -> Reply:
    if args:
        return fail(lab_line('arguments', word='whoami') + '\n')
    return Reply(session.user + '\n')


def clear(session, args: list[str]) -> Reply:
    return Reply(clear=True)


def history(session, args: list[str]) -> Reply:
    """`history` (bash: "%5d  %s"), `history -c` empties it."""
    if args == ['-c']:
        session.history.clear()
        session.shell.read = 0
        return Reply()
    if args:
        return fail(lab_line('arguments', word='history') + '\n')
    return Reply(''.join(f'{number:5d}  {line}\n'
                         for number, line in enumerate(session.history, 1)))


def leave(session, args: list[str]) -> Reply:
    return session.leave()


PROGRAMS = {
    'clear': clear,
    'exit': leave,
    'history': history,
    'hostname': hostname,
    'ip': ip.ip,
    'logout': leave,
    'ping': ping.ping,
    'tracepath': tracepath.tracepath,
    'whoami': whoami,
}
# the commands command-not-found's database has (bash's own commands and aliases are not;
# tracert and ipconfig only have commands near them)
COMMANDS = (frozenset(PROGRAMS) | NOT_SIMULATED | frozenset(
    name for name, text in NOT_INSTALLED.items() if 'can be installed' in text)) - SHELL_ONLY
