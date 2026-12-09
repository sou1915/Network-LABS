"""Atomic offline topology edits, validated by the native manifest grammar."""
import copy
import ipaddress
import re
from .spec import validate


def typed_address(text, label='Adresse', example='192.168.1.10'):
    """An IPv4 address typed in a form, said in French when it is not one (Python's own reasons are English)."""
    try:
        return str(ipaddress.IPv4Address(text.strip()))
    except ValueError:
        raise ValueError(f'{label} « {text.strip()} » : pas une adresse IPv4. Quatre nombres de 0 à 255 séparés par des points, '
                         f'par exemple {example}.') from None


def typed_interface(text):
    """A port's address typed in a form, as the project keeps it ('10.0.0.10/24'): a.b.c.d/n, a.b.c.d/255.255.255.0 or
    « a.b.c.d 255.255.255.0 ». A mask is asked for: without one the address would be a /32, a network of itself alone."""
    text = re.sub(r'\s*/\s*', '/', ' '.join(text.split()))
    if not text:
        return ''
    address, _, mask = (text if '/' in text else text.replace(' ', '/', 1)).partition('/')
    typed_address(address, example='192.168.1.10/24')
    if not mask:
        raise ValueError(f'{address} : il manque le masque. Écrire par exemple {address}/24 (masque 255.255.255.0).')
    try:
        return str(ipaddress.IPv4Interface(f'{address}/{mask}'))
    except ValueError:
        raise ValueError(f'« {mask} » : pas un masque. De /0 à /32 (par exemple /24), ou en points (255.255.255.0).') from None


def add_node(spec, *, name, role, rootfs, ports=1, address='',firewall=None,model=None):
    draft=copy.deepcopy(spec)
    if role not in ('host','switch','router','firewall'):
        raise ValueError('Création graphique : poste Linux, switch ou routeur OCI.')
    if type(ports) is not int or not 1<=ports<=16:
        raise ValueError('Choisir entre 1 et 16 interfaces.')
    if role == 'switch' and address.strip():
        raise ValueError(f'{name} : les ports d’un switch n’ont pas d’adresse IP ; laisser le champ vide '
                         '(une adresse de gestion se met sur une interface VLAN).')
    draft['nodes'].append({'name':name,'role':role,'runtime':'oci','rootfs':rootfs,
                           'interfaces':{f'eth{i}':typed_interface(address) if i==0 else '' for i in range(ports)}})
    if firewall is not None:
        draft['nodes'][-1]['firewall']=copy.deepcopy(firewall)
    if model:
        # A vendor model: its port names become aliases of the container's eth ports (gi1/0/1 -> eth0, ...).
        from .native_models import aliases
        node=draft['nodes'][-1]
        node['model']=model
        node['interface_aliases']=aliases(model,list(node['interfaces']))
    return validate(draft)


def add_microvm_node(spec, *, name, role, kernel, disk, ports=1, addresses='', memory_mib=128, vcpus=1, model=None):
    """Add a Firecracker node to a draft.

    addresses: one IPv4/prefix per port, comma-separated; "dhcp" for a one-port host that
    takes its address from a DHCP server; ignored for a switch, whose ports stay unnumbered.
    """
    if role not in ('host', 'switch', 'router', 'firewall'):
        raise ValueError('Micro-VM : poste, switch, routeur ou pare-feu.')
    from .native_models import MICROVM_PORTS
    if type(ports) is not int or not 1 <= ports <= MICROVM_PORTS:
        raise ValueError(f'Une micro-VM a de 1 à {MICROVM_PORTS} interfaces (eth0..eth{MICROVM_PORTS - 1}).')
    node = {'name': name, 'role': role, 'runtime': 'firecracker', 'kernel': kernel, 'disk': disk,
            'memory_mib': memory_mib, 'vcpus': vcpus}
    text = addresses.strip()
    if role == 'switch':
        node['interfaces'] = {f'eth{i}': '' for i in range(ports)}
    elif text.lower() == 'dhcp':
        if role != 'host' or ports != 1:
            raise ValueError('DHCP : uniquement pour un poste à une interface.')
        node.update(interfaces={'eth0': ''}, dhcp_clients=['eth0'])
    elif not text:
        node['interfaces'] = {f'eth{i}': '' for i in range(ports)}  # unconfigured, as a new device: set from its terminal
    else:
        values = [typed_interface(value) for value in text.split(',')]
        if len(values) != ports:
            raise ValueError(f'Donner une adresse IPv4/préfixe par interface ({ports}) ou rien, séparées par des virgules, '
                             'ou « dhcp ».')
        node['interfaces'] = {f'eth{i}': value for i, value in enumerate(values)}
    if role == 'firewall':
        node['firewall'] = {'default': 'drop', 'stateful': True, 'rules': [], 'nat': []}
    if model:
        node['model'] = model  # Micro-VM ports keep their eth names: guests take no interface aliases.
    draft = copy.deepcopy(spec)
    draft['nodes'].append(node)
    return validate(draft)


def connect(spec, a, b):
    draft=copy.deepcopy(spec)
    draft['links'].append([list(a),list(b)])
    from .spanning_tree import close_loops
    return validate(close_loops(draft))  # a cable that closes a switch loop turns STP on, as on a Catalyst


def disconnect(spec, a, b):
    draft=copy.deepcopy(spec);endpoints={tuple(a),tuple(b)}
    matches=[link for link in draft['links'] if {tuple(e) for e in link}==endpoints]
    if len(matches)!=1:
        raise ValueError('Le câble sélectionné ne correspond plus au brouillon.')
    draft['links'].remove(matches[0])
    return validate(draft)


def remove_node(spec, name):
    draft=copy.deepcopy(spec)
    if not any(n['name']==name for n in draft['nodes']):
        raise ValueError('Équipement absent du brouillon.')
    draft['nodes']=[n for n in draft['nodes'] if n['name']!=name]
    draft['links']=[link for link in draft['links'] if all(e[0]!=name for e in link)]
    if 'external' in draft:
        draft['external']=[e for e in draft['external'] if e['node']!=name]
        if not draft['external']:
            draft.pop('external')
    return validate(draft)


def free_ports(spec,name):
    node=next((n for n in spec['nodes'] if n['name']==name),None)
    if node is None:raise ValueError('Équipement absent du brouillon.')
    from .external import ports as external_ports
    occupied={tuple(e) for link in spec['links'] for e in link}|external_ports(spec)
    return [p for p in node['interfaces'] if (name,p) not in occupied]


def next_port(spec,name):
    """The port a Linux container gets when a cable needs one more (a micro-VM keeps its model's ports)."""
    node=next((n for n in spec['nodes'] if n['name']==name),None)
    if node is None:
        raise ValueError('Équipement absent du brouillon.')
    if node['runtime']!='oci':
        count=len(node['interfaces'])
        cabled='son seul port est câblé' if count==1 else f'ses {count} ports sont câblés'
        raise ValueError(f'{name} n’a plus de port libre ({cabled}) : retirer un de ses câbles (clic droit dessus) avant d’en '
                         'brancher un autre.')
    if len(node['interfaces'])>=64:
        raise ValueError(f'{name} : 64 ports au plus.')
    return next(f'eth{i}' for i in range(100) if f'eth{i}' not in node['interfaces'])


def add_port(spec,name,port):
    draft=copy.deepcopy(spec)
    if next_port(draft,name)!=port:raise ValueError('Le nouveau port ne correspond plus au brouillon.')
    next(n for n in draft['nodes'] if n['name']==name)['interfaces'][port]=''
    return validate(draft)


def configure_node(spec,name,*,new_name,port,address,gateway,enabled):
    """Edit one physical port and basic identity without guessing advanced refs."""
    draft=copy.deepcopy(spec)
    node=next((n for n in draft['nodes'] if n['name']==name),None)
    if node is None:
        raise ValueError('Configuration de base : équipement existant requis.')
    guest=node['runtime']=='firecracker'
    if guest and not enabled:
        raise ValueError('MicroVM : un port ne peut pas être désactivé dans le brouillon ; débrancher le câble.')
    if port not in node['interfaces']:raise ValueError('Choisir une interface physique existante.')
    if not all(isinstance(v,str) for v in (new_name,address,gateway)) or type(enabled) is not bool:
        raise ValueError('Nom, IPv4 et passerelle textuels ; état du port booléen requis.')
    if new_name!=name:
        def referenced(value):
            if isinstance(value,dict):return any(k==name or referenced(v) for k,v in value.items())
            if isinstance(value,list):return any(referenced(v) for v in value)
            return value==name
        if any(n.get('startup') or n.get('command',['/bin/sleep','2147483647'])!=['/bin/sleep','2147483647'] or referenced({k:v for k,v in n.items() if k!='name'}) for n in draft['nodes']):
            raise ValueError('Référence avancée à cet équipement : renommer explicitement dans le JSON.')
        node['name']=new_name
        for link in draft['links']:
            for endpoint in link:
                if endpoint[0]==name:endpoint[0]=new_name
        for entry in draft.get('external',[]):
            if entry['node']==name:
                entry['node']=new_name
    node['interfaces'][port]=typed_interface(address)
    if gateway.strip():
        node['gateway']=typed_address(gateway,'Passerelle','192.168.1.1')
    else:
        node.pop('gateway',None)
    if not guest:
        shutdown=[p for p in node.get('shutdown',[]) if p!=port]
        if not enabled:
            shutdown.append(port)
        node['shutdown']=shutdown
    return validate(draft)


def set_external(spec,node,port,mode,value):
    """Join a free port to this computer: « nat » with the computer's gateway address (10.250.0.1/24), or « bridge »
    with a bridge name (nlbr0). An exit already on that port is replaced."""
    draft=copy.deepcopy(spec)
    entries=[e for e in draft.get('external',[]) if (e['node'],e['port'])!=(node,port)]
    base='Internet' if mode=='nat' else 'Pont'
    taken={n['name'] for n in draft['nodes']}|{e['name'] for e in entries}
    name=next(base+('' if i==1 else str(i)) for i in range(1,100) if base+('' if i==1 else str(i)) not in taken)
    entry={'name':name,'node':node,'port':port,'mode':mode,('address' if mode=='nat' else 'bridge'):value}
    draft['external']=entries+[entry]
    host=next(n for n in draft['nodes'] if n['name']==node)
    if mode=='nat' and host.get('role')=='host' and host['runtime']=='firecracker':
        # A PC on the Internet exit takes its address there by DHCP (the exit's dnsmasq), as on a home network.
        old=host['interfaces'].get(port)
        if old and host.get('gateway') and ipaddress.IPv4Address(host['gateway']) in ipaddress.IPv4Interface(old).network:
            host.pop('gateway')
        host['interfaces'][port]=''
        host['dhcp_clients']=sorted(set(host.get('dhcp_clients') or [])|{port})
    return validate(draft)


def remove_external(spec,node,port):
    draft=copy.deepcopy(spec)
    entries=[e for e in draft.get('external',[]) if (e['node'],e['port'])!=(node,port)]
    if len(entries)==len(draft.get('external',[])):
        raise ValueError('Aucune sortie vers l’extérieur sur ce port.')
    draft['external']=entries
    if not entries:
        draft.pop('external')
    return validate(draft)


def next_nat_address(spec):
    """A gateway address for a new NAT exit: 10.250.0.1/24, else the next /24 no exit of the lab uses."""
    import ipaddress
    used=[ipaddress.IPv4Interface(e['address']).network for e in spec.get('external',[]) if e['mode']=='nat']
    for third in range(250,256):
        network=ipaddress.IPv4Network(f'10.{third}.0.0/24')
        if not any(network.overlaps(u) for u in used):
            return f'10.{third}.0.1/24'
    return '10.250.0.1/24'
