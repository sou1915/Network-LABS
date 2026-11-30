"""Privileged smoke tests in fresh Linux network namespaces, with real ICMP traffic."""
from contextlib import ExitStack
import json
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory

from .access import Access, NamespacePort
from . import tunnel


def run(*args):
    return subprocess.check_output(args, text=True, timeout=30)


def namespace(stack):
    name = 'nlx' + secrets.token_hex(4)
    run('ip','netns','add',name)
    stack.callback(run,'ip','netns','del',name)
    return name


def ip(ns,*args):
    return run('ip','-n',ns,*args)


def pair(a, left, b, right):
    ip(a,'link','add',left,'type','veth','peer','name',right,'netns',b)
    ip(a,'link','set',left,'up')
    ip(b,'link','set',right,'up')


def ping(ns, addr, expected=True):
    for _ in range(3 if expected else 1):
        proc = subprocess.run(['ip','netns','exec',ns,'ping','-n','-c1','-W1',addr],capture_output=True,timeout=4)
        if proc.returncode == (0 if expected else 1):
            return
    raise RuntimeError(f'ping {ns} -> {addr}, expected {expected}: {proc.stdout!r} {proc.stderr!r}')


def switch_test(stack, folder):
    sw, left, right = (namespace(stack) for _ in range(3))
    ip(sw,'link','add','br0','type','bridge','vlan_filtering','1')
    ip(sw,'link','set','br0','up')
    for num, end in enumerate((left,right)):
        port = 'eth'+str(num)
        pair(sw,port,end,'edge')
        ip(sw,'link','set',port,'master','br0')
        run('bridge','-n',sw,'vlan','add','dev',port,'vid','10','pvid','untagged')
        run('bridge','-n',sw,'vlan','del','dev',port,'vid','1')
        ip(end,'addr','add',f'192.0.2.{num+1}/30','dev','edge')
    store = Access(folder,NamespacePort(sw))
    store.init()
    ping(left,'192.0.2.2')
    assert store.set(20)['observed']==20
    ping(left,'192.0.2.2',False)
    assert store.set(10)['observed']==10
    ping(left,'192.0.2.2')
    print('PASS sysrepo / eth1: VLAN 10 reachable, VLAN 20 blocked, VLAN 10 reachable',flush=True)


def tunnel_test(stack, root):
    sites = [namespace(stack),namespace(stack)]
    pair(sites[0],'wan0',sites[1],'wan0')
    folders = [root/'site-a',root/'site-b']
    for folder in folders:
        folder.mkdir(mode=0o700)
    keys = [tunnel.identity(folder) for folder in folders]
    for n, (ns,folder) in enumerate(zip(sites,folders)):
        ip(ns,'addr','add',f'198.51.100.{n+1}/30','dev','wan0')
        ip(ns,'link','add','labbr','type','bridge')
        ip(ns,'link','set','labbr','up')
        config = tunnel.config('AB'[n],'labbr',f'198.51.100.{2-n}',keys[1-n],51820)
        tunnel.save(folder/'tunnel.json',json.dumps(config))
        base = ['ip','netns','exec',ns,sys.executable,'-m','experiments.integrations','--state',str(folder),'tunnel']
        run(*base,'up')
        stack.callback(run,*base,'down')
        ip(ns,'link','add','link','labbr','name','test20','type','vlan','id','20')
        ip(ns,'link','set','test20','up')
        ip(ns,'addr','add',f'203.0.113.{n+1}/30','dev','test20')
    ping(sites[0],'203.0.113.2')
    for ns in sites:
        handshake = run('ip','netns','exec',ns,'wg','show','nl-wg','latest-handshakes').split()
        if not handshake or int(handshake[-1]) <= 0:
            raise RuntimeError('WireGuard handshake missing.')
    ip(sites[0],'link','set','nl-gre','down')
    ping(sites[0],'203.0.113.2',False)
    ip(sites[0],'link','set','nl-gre','up')
    ping(sites[0],'203.0.113.2')
    print('PASS WireGuard handshake / VLAN 20 over GRETAP: reachable, tunnel-down blocked, restored',flush=True)


if __name__ == '__main__':
    with TemporaryDirectory(prefix='nl-int-') as temporary, ExitStack() as stack:
        root = Path(temporary)
        switch_test(stack,root)
        tunnel_test(stack,root)
