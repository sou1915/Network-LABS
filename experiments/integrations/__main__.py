"""CLI and local web entry points for the three experimental integrations."""
import argparse
import json
from pathlib import Path
import subprocess

from . import console, desktop, tunnel
from .access import Access, NamespacePort


def main():
    import os
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state', type=Path, default=Path(os.environ.get('NL_INTEGRATION_STATE','~/.local/state/network-labs-integrations')).expanduser())
    backend = p.add_mutually_exclusive_group()
    backend.add_argument('--netns', help='explicit OCI switch namespace containing br0 and eth1')
    backend.add_argument('--guest', type=Path, default=os.environ.get('NL_SWITCH_VSOCK'), help='SW1 guest.vsock')
    sub = p.add_subparsers(dest='command', required=True)
    for name in ('init','serve','show','sync'):
        sub.add_parser(name)
    port = sub.add_parser('switchport')
    port.add_argument('access',choices=['access'])
    port.add_argument('vlan',choices=['vlan'])
    port.add_argument('value',type=int)
    wg = sub.add_parser('tunnel').add_subparsers(dest='op',required=True)
    for name in ('key','up','down'):
        wg.add_parser(name)
    save = wg.add_parser('configure')
    save.add_argument('side',choices=('A','B'))
    save.add_argument('bridge')
    save.add_argument('address')
    save.add_argument('peer_key')
    save.add_argument('--port',type=int,default=51820)
    rdp = sub.add_parser('rdp')
    rdp.add_argument('host')
    rdp.add_argument('--port',type=int,default=3389)
    rdp.add_argument('--login',default='operator')
    args = p.parse_args()
    folder = args.state.resolve()
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    try:
        guest = NamespacePort(args.netns) if args.netns else args.guest
        if args.command == 'serve':
            console.serve(folder,guest)
        elif args.command == 'rdp':
            password = desktop.profile(folder,args.host,args.port,args.login)
            print(f'Guacamole login: {args.login}\nOne-time display of Guacamole password: {password}')
        elif args.command == 'tunnel':
            if args.op == 'key':
                print(tunnel.identity(folder))
            elif args.op == 'configure':
                c = tunnel.config(args.side,args.bridge,args.address,args.peer_key,args.port)
                if c['peer_key'] == tunnel.identity(folder):
                    raise ValueError('Local and peer keys must differ.')
                tunnel.save(folder/'tunnel.json',json.dumps(c))
            else:
                tunnel.activate(folder,args.op=='up')
        else:
            store = Access(folder,guest)
            if args.command == 'init':
                store.init()
            elif args.command == 'show':
                print(json.dumps(store.status(),ensure_ascii=False))
            else:
                print(json.dumps(store.set(args.value if args.command=='switchport' else None),ensure_ascii=False))
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        p.exit(1,f'{exc}\n')


if __name__=='__main__':
    main()
