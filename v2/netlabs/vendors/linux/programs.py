"""The commands a line can run, and the small ones: hostname, whoami, clear, history, exit.

NOT_SIMULATED: commands a fresh Ubuntu Server 24.04 has (its packages read in Ubuntu's
cloud image manifest: coreutils, procps, iproute2, bind9-dnsutils, curl, openssh-client,
telnet, tcpdump...) that the lab does not simulate. bash's own commands (BUILTINS) and
/etc/skel/.bashrc's aliases are not programs: sudo does not find them.
"""

from __future__ import annotations

from ...cli.reply import Reply, fail
from . import ip, ping, tracepath
from .text import lab_line

BUILTINS = frozenset('''
    alias bg bind builtin cd command declare dirs disown echo enable eval exec exit export fc
    fg getopts hash help history jobs kill let local logout popd printf pushd pwd read
    readonly return set shift shopt source suspend test times trap type typeset ulimit umask
    unalias unset wait
'''.split())
ALIASES = frozenset(('ll', 'la', 'l'))  # /etc/skel/.bashrc
PROGRAMS_TOO = frozenset(('echo', 'kill', 'printf', 'pwd', 'test'))  # /usr/bin has them too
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
