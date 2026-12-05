"""Typed terminal/sudo handoff. Only the unprivileged client writes GUI results."""
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from .spec import identifier,load

ACTIONS=('start','status','stop','inspect','verify','firewall','routing','show','ping','mission','trace','consoles')
SOURCE=Path(__file__).resolve().parents[2]
BOOTSTRAP='import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("network_labs.appliances.ui_bridge",run_name="__main__")'
CLI_BOOTSTRAP='import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("network_labs.appliances",run_name="__main__")'


def private_json(path,value):
    path=Path(path);fd,temporary=tempfile.mkstemp(prefix='.native-gui-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:json.dump(value,stream,ensure_ascii=False,indent=2)
        os.replace(temporary,path)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)


def public_topology(spec):
    nodes=[{k:node[k] for k in ('name','role','runtime','interfaces','model') if k in node} for node in spec['nodes']]
    graph={'name':spec['name'],'nodes':nodes,'links':spec['links']}
    if spec.get('external'):  # ports joined to this computer, drawn as a cloud beside their device
        graph['external']=[{k:e[k] for k in ('name','node','port','mode','address','bridge') if k in e} for e in spec['external']]
    return graph


def observed_states(status):
    """Per-node GUI state from a status report: container state, or whether a micro-VM's VMM is alive."""
    states = {}
    for node in status['nodes']:
        if node.get('runtime') == 'firecracker':
            # A live VMM is a running node; guest readiness is reported separately by the guest agent.
            states[node['name']] = {'status': 'running' if node.get('vmm_alive') else 'stopped', 'memory': node.get('vmm_memory_bytes')}
        else:
            states[node['name']] = {'status': (node.get('state') or {}).get('status', 'invité non vérifié'),
                                    'memory': node.get('memory_current_bytes')}
    return states


def validate_topology(graph):
    if not isinstance(graph,dict) or not {'name','nodes','links'}<=set(graph)<={'name','nodes','links','external'}:
        raise ValueError('Invalid native topology.')
    identifier(graph['name'])
    if not isinstance(graph['nodes'],list) or len(graph['nodes'])>256:
        raise ValueError('Invalid topology nodes.')
    nodes={}
    for node in graph['nodes']:
        required,allowed={'name','role','runtime','interfaces'},{'name','role','runtime','interfaces','model'}
        if not isinstance(node,dict) or not required<=set(node)<=allowed:
            raise ValueError('Invalid topology node.')
        if 'model' in node and not isinstance(node['model'],str):
            raise ValueError('Invalid topology model.')
        name=identifier(node['name'])
        if name in nodes or node['runtime'] not in ('oci','firecracker') or node['role'] not in ('host','switch','router','firewall'):
            raise ValueError('Invalid topology identity.')
        if not isinstance(node['interfaces'],dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in node['interfaces'].items()):
            raise ValueError('Invalid topology interfaces.')
        nodes[name]=node
    if not isinstance(graph['links'],list) or len(graph['links'])>16384:raise ValueError('Invalid topology links.')
    for link in graph['links']:
        if not isinstance(link,list) or len(link)!=2:raise ValueError('Invalid topology link.')
        for endpoint in link:
            if not isinstance(endpoint,list) or len(endpoint)!=2 or not all(isinstance(x,str) for x in endpoint):raise ValueError('Invalid link endpoint.')
            name,port=endpoint
            if name not in nodes or port not in nodes[name]['interfaces']:raise ValueError('Unknown topology endpoint.')
    for entry in graph.get('external',[]):
        if (not isinstance(entry,dict) or not {'name','node','port','mode'}<=set(entry)<={'name','node','port','mode','address','bridge'}
                or not all(isinstance(v,str) for v in entry.values()) or entry['mode'] not in ('nat','bridge')
                or entry['node'] not in nodes or entry['port'] not in nodes[entry['node']]['interfaces']):
            raise ValueError('Invalid topology exit.')
    return graph


def backend(action,target,node=None,destination=None):
    from .runtime import Manager
    from .radius_server import redact
    if action not in ACTIONS:raise ValueError('Unknown native GUI operation.')
    if action in ('inspect','verify','firewall','routing','show','ping','mission','trace'):
        identifier(node)
    elif node is not None:
        raise ValueError('Unexpected node argument.')
    if action=='verify':
        identifier(destination)
    elif action in ('ping','trace'):
        ipaddress.IPv4Address(destination)
    elif action=='mission' and destination is not None:
        from .missions import decode_probes
        decode_probes(destination)  # a generated scenario's own pings
    elif destination is not None:
        raise ValueError('Unexpected destination argument.')
    spec=load(target) if action in ('start','firewall','routing') else None
    lab=spec['name'] if spec else identifier(target)
    if action=='trace':
        # Recording must not hold the lab lock: each capture takes it only while it starts.
        from .packet_trace import trace
        data=trace(lab,node,destination)
        with Manager(lab).locked() as manager:
            topology=public_topology(manager.read()['spec'])
        return {'ok':True,'action':action,'lab':lab,'topology':topology,'data':redact(data)}
    resumed=False
    with Manager(lab).locked() as manager:
        if action=='start':
            if manager.directory.exists():  # recorded by an earlier session: closed without ■ Arrêter, or a stop that failed
                if manager.running_nodes():
                    resumed=True  # still running: shown as it is (■ Arrêter, then ▶ Démarrer, applies the project's changes)
                else:
                    manager.stop()  # nothing runs any more: what it left is cleared, then the lab starts afresh
            if not resumed:
                manager.start(spec)
        if action=='firewall':
            # The saved project's policy for that node replaces the running one (rollback on failure).
            declared=next((n for n in spec['nodes'] if n['name']==node and n.get('firewall') is not None),None)
            if declared is None:
                raise ValueError('The saved project has no firewall policy for this node.')
            firewall_result=manager.configure_firewall(node,declared['firewall'])
        topology=public_topology(manager.read()['spec'])
        if action=='stop':manager.stop();data={'stopped':lab}
        elif action=='inspect':data=manager.inspect(node)
        elif action=='show':
            data=manager.observe_node(node)
        elif action=='ping':
            data=manager.ping_node(node,destination)
        elif action=='mission':
            # NODE carries the mission id: its pings run from the running guests of this lab.
            from .missions import run_real
            data=run_real(manager,node,destination)
        elif action=='firewall':
            data=firewall_result
        elif action=='routing':
            # The saved project's node: its static routes, gateway and OSPF replace the running ones (rollback on failure).
            declared=next((n for n in spec['nodes'] if n['name']==node),None)
            if declared is None:
                raise ValueError('The saved project has no such node.')
            data=manager.configure_routing(node,declared)
        elif action=='verify':
            from .verify import verify
            data=verify(manager,node,destination,count=2,bidirectional=True)
        else:data=manager.status()
        if resumed:
            data['resumed']=True
    return {'ok':True,'action':action,'lab':lab,'topology':topology,'data':redact(data)}


def validate_request(request):
    if not isinstance(request,dict) or set(request)!={'id','owner_uid','action','target','lab','node','destination'}:
        raise ValueError('Invalid GUI request envelope.')
    if not isinstance(request['id'],str) or not re.fullmatch('[0-9a-f]{32}',request['id']):raise ValueError('Invalid request identity.')
    if type(request['owner_uid']) is not int or request['owner_uid']!=os.geteuid():raise ValueError('GUI request owner differs.')
    action=request['action'];identifier(request['lab'])
    if action not in ACTIONS:raise ValueError('Unknown GUI operation.')
    target=request['target']
    if not isinstance(target,str) or '\0' in target or len(target)>4096:raise ValueError('Invalid operation target.')
    if action in ('start','firewall','routing'):
        if not Path(target).is_absolute():
            raise ValueError('Start and firewall require an absolute manifest snapshot.')
    elif target!=request['lab']:raise ValueError('Operation lab differs.')
    if action in ('inspect','verify','firewall','routing','show','ping','mission','trace'):
        identifier(request['node'])
    elif request['node'] is not None:
        raise ValueError('Unexpected node argument.')
    if action=='verify':
        identifier(request['destination'])
    elif action in ('ping','trace'):
        if not isinstance(request['destination'],str):
            raise ValueError('Ping requires an IPv4 destination.')
        ipaddress.IPv4Address(request['destination'])
    elif action=='mission' and request['destination'] is not None:
        from .missions import decode_probes
        decode_probes(request['destination'])
    elif request['destination'] is not None:
        raise ValueError('Unexpected destination argument.')
    return request


def client_args(request_path):
    return [sys.executable,'-I','-c',BOOTSTRAP,str(SOURCE),'--request',str(request_path)]


def execute_request(request):
    validate_request(request)
    # Authentication keeps the real terminal's stdin/stderr: no password enters
    # a widget, result file, pipe capture, argv or application log.
    auth=subprocess.run(['sudo','-v'])
    if auth.returncode:return {'ok':False,'error':'Authentification sudo annulée ou refusée.'}
    # « consoles » re-activates the in-app terminals of a running lab: the status of the lab, then the server.
    action='status' if request['action']=='consoles' else request['action']
    args=['sudo','-n',sys.executable,'-I','-c',BOOTSTRAP,str(SOURCE),'--backend',action,request['target']]
    if request['node'] is not None:args.append(request['node'])
    if request['destination'] is not None:args.append(request['destination'])
    result=subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,text=True)
    try:
        if len(result.stdout)>8*1024*1024:raise ValueError('Response budget exceeded.')
        payload=json.loads(result.stdout)
        if not isinstance(payload,dict) or type(payload.get('ok')) is not bool:raise ValueError('Invalid response.')
        if payload['ok'] and (result.returncode or payload.get('action')!=action or payload.get('lab')!=request['lab']):
            raise ValueError('Response context differs.')
        if payload['ok']:
            validate_topology(payload.get('topology'))
            if payload['topology']['name']!=request['lab'] or not isinstance(payload.get('data'),dict):raise ValueError('Invalid backend data.')
            payload['action']=request['action']
            if request['action'] in ('start','status','consoles'):
                payload['consoles']=start_consoles(request['lab'])
        return payload
    except (ValueError,TypeError):
        return {'ok':False,'uncertain':True,'error':'Résultat backend non confirmé ; actualiser l’état réel.'}


def start_consoles(lab):
    """The lab's console server, started in the background with the sudo just given (the in-app terminals need no
    other password). Already running: nothing to do. Returns whether the terminals are available."""
    from .console_server import available
    if available(lab):
        return True
    command=['sudo','-n',sys.executable,'-I','-c',CLI_BOOTSTRAP,str(SOURCE),'console-server',lab,str(os.getuid())]
    try:
        subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    except OSError:
        return False
    import time
    for _ in range(30):
        if available(lab):
            return True
        time.sleep(.2)
    return False


def read_result(path,request):
    import stat
    info=Path(path).lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)!=0o600 or info.st_size>8*1024*1024:
        raise ValueError('Invalid private GUI result.')
    value=json.loads(Path(path).read_text())
    if value.get('id')!=request['id'] or value.get('lab')!=request['lab'] or value.get('action')!=request['action']:
        raise ValueError('Stale or foreign GUI result.')
    if not isinstance(value.get('response'),dict) or type(value['response'].get('ok')) is not bool:raise ValueError('Invalid GUI result.')
    if value['response']['ok'] and (value['response'].get('lab')!=request['lab'] or value['response'].get('action')!=request['action']):
        raise ValueError('Backend response context differs.')
    return value['response']


def main(argv=None):
    argv=sys.argv[1:] if argv is None else argv
    if len(argv) in (3,4,5) and argv[0]=='--backend':
        try:payload=backend(*argv[1:])
        except (OSError,ValueError,TypeError,KeyError,RuntimeError,subprocess.SubprocessError) as error:
            payload={'ok':False,'error':str(error)}
        print(json.dumps(payload,ensure_ascii=False));return 0 if payload['ok'] else 1
    if len(argv)==2 and argv[0]=='--request':
        path=Path(argv[1]);request=validate_request(json.loads(path.read_text()))
        try:response=execute_request(request)
        except (OSError,ValueError,subprocess.SubprocessError) as error:response={'ok':False,'uncertain':True,'error':str(error)}
        try:private_json(path.parent/'result.json',{'id':request['id'],'lab':request['lab'],'action':request['action'],'response':response})
        except OSError:pass  # GUI may have closed; never stop a lab as a side effect.
        print(json.dumps(response,ensure_ascii=False,indent=2))
        if sys.stdin.isatty():
            try:input('Entrée pour fermer…')
            except (EOFError,KeyboardInterrupt):pass
        return 0 if response['ok'] else 1
    raise ValueError('Expected a typed GUI request or backend operation.')


if __name__=='__main__':raise SystemExit(main())
