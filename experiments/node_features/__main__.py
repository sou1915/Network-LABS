"""Start a local lab, inspect it via CLI, or exercise a complete cold restore."""
import argparse
from contextlib import contextmanager
import fcntl
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import signal
import sys
import shutil
from pathlib import Path
import tempfile
import urllib.error
import urllib.request

from .lab import CHOICES, DEFAULT, Lab, save_json


@contextmanager
def running(image, work, saved):
    lab = Lab(image, work, saved)
    try:
        yield lab
    finally:
        lab.fleet.close()


def acceptance(image, output):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='run-', dir=output) as temp:
        work = Path(temp)
        saved = work / 'saved.json'
        changed = {'acl': 'allow', 'export': 'both', 'dns': 'allow', 'vpn': 'down'}
        with running(image, work / 'initial', saved) as lab:
            initial = lab.state()
            lab.change(changed)
            modified = lab.save()
        with running(image, work / 'restored', saved) as lab:
            restored = lab.state()
            if restored['policy'] != changed or any(restored['boot_ids'][n] == old for n, old in initial['boot_ids'].items()):
                raise RuntimeError('Cold restore did not reproduce saved policy in fresh guests')
            returned = lab.change(DEFAULT)
        for run in ('initial', 'restored'):
            shutil.copyfile(work / run / 'wan.pcap', output / f'{run}-wan.pcap')
        result = dict(initial=initial, changed=modified, restored=restored, returned=returned)
        save_json(output / 'result.json', result)
    print('PASS · 6 new boot IDs · firewall / FRR / DNS / IPsec verified before and after restore', flush=True)


def serve(lab, port):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, code, data, media='application/json'):
            payload = json.dumps(data).encode() if media == 'application/json' else data
            self.send_response(code)
            self.send_header('Content-Type', media)
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(payload)

        def local(self):
            port = self.server.server_port
            hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
            origin = self.headers.get('Origin')
            return self.headers.get('Host') in hosts and (origin is None or origin in {'http://' + h for h in hosts})

        def do_GET(self):
            if not self.local():
                self.respond(403, {})
            elif self.path == '/':
                self.respond(200, Path(__file__).with_name('index.html').read_bytes(), 'text/html; charset=utf-8')
            elif self.path.startswith('/devices/') and self.path[9:] in {
                    name + '@100.png' for name in ('router', 'switch', 'firewall', 'server', 'host-blue', 'host-red')}:
                assets = Path(__file__).resolve().parents[2] / 'network_labs/appliances/assets/devices'
                self.respond(200, (assets / self.path[9:]).read_bytes(), 'image/png')
            elif self.path == '/state':
                self.respond(200, lab.state())
            else:
                self.respond(404, {})

        def do_POST(self):
            if not self.local() or self.headers.get('Content-Type') != 'application/json':
                return self.respond(403, {})
            try:
                length = int(self.headers.get('Content-Length', '-1'))
                if not 0 < length <= 2048:
                    raise ValueError('Invalid request size')
                body = json.loads(self.rfile.read(length))
                if self.path == '/apply':
                    if not isinstance(body, dict) or not body.keys() <= CHOICES.keys():
                        raise ValueError('Unknown policy field')
                    state = lab.change({**lab.policy, **body})
                elif self.path == '/verify':
                    state = lab.refresh()
                elif self.path == '/save':
                    state = lab.save()
                else:
                    return self.respond(404, {})
                self.respond(200, state)
            except (ValueError, RuntimeError, OSError) as err:
                self.respond(422, {'error': str(err)})

    with HTTPServer(('127.0.0.1', port), Handler) as server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('web', 'test', 'show', 'apply', 'verify', 'save'))
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8793)
    for key, values in CHOICES.items():
        parser.add_argument('--' + key, choices=values)
    args = parser.parse_args()
    if args.action == 'test':
        args.state.mkdir(parents=True, exist_ok=True)
        with (args.state / 'test.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acceptance(args.image, args.state / 'evidence')
    elif args.action == 'web':
        args.state.mkdir(parents=True, exist_ok=True)
        with (args.state / 'web.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with running(args.image, args.state / 'live', args.state / 'saved.json') as lab:
                serve(lab, args.port)
    else:
        url = f'http://127.0.0.1:{args.port}/'
        def request(path, data=None):
            req = urllib.request.Request(url + path, headers={'Content-Type': 'application/json'},
                                         data=None if data is None else json.dumps(data).encode())
            try:
                with urllib.request.urlopen(req, timeout=150) as response:
                    return json.load(response)
            except urllib.error.HTTPError as exc:
                raise SystemExit(json.load(exc).get('error', str(exc))) from exc
        if args.action == 'show':
            state = request('state')
        elif args.action == 'apply':
            changes = {k: getattr(args, k) for k in CHOICES if getattr(args, k) is not None}
            state = request('apply', changes)
        else:
            state = request(args.action, {})
        print(json.dumps(state, indent=2))


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main()
    except KeyboardInterrupt:
        pass
