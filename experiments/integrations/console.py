"""Loopback experiment workbench. Privileged host networking remains a CLI operation."""
from html import escape as h
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import subprocess
from urllib.parse import parse_qs
from urllib.request import urlopen

from . import desktop, tunnel
from .access import Access

PAGES = {'/': 'Port VLAN', '/tunnel': 'Tunnel Ethernet', '/rdp': 'Bureau Windows'}
CSS = Path(__file__).with_name('console.css').read_text()


def field(name, label, value='', kind='text'):
    return (f'<label for="{name}">{label}</label><input required id="{name}" name="{name}" '
            f'type="{kind}" value="{h(str(value), quote=True)}">')


def layer(folder, guest, token, page, origin, message=''):
    hidden = f'<input type="hidden" name="token" value="{token}">'
    content = ''
    try:
        if page == '/':
            state = Access(folder, guest).status()
            vlan = state['desired']
            content = f'''<h1>VLAN du port d’accès</h1><p>SW1 · eth1 · Modèle network-labs-access</p><div class="grid">
            <section><h2>Configuration sysrepo</h2><div class="num">VLAN {vlan}</div>
            <form method="post">{hidden}{field('vlan', 'VLAN demandé (1–4094)', vlan, 'number')}
            <button>Enregistrer le VLAN</button></form></section>
            <section><h2>État lu dans le switch</h2><div class="num">{state['observed'] or '—'}</div>
            <p>{h(state['state'])}</p><form method="post">{hidden}<button name="sync" value="1" {"" if guest else "disabled"}>Synchroniser le port</button></form></section></div>
            <section><h2>Commande CLI équivalente</h2><pre>python3 -m experiments.integrations switchport access vlan {vlan}</pre>
            <p>Le CLI et ce formulaire écrivent dans le même datastore. La valeur observée est lue sur le bridge Linux du switch.</p></section>'''
        elif page == '/tunnel':
            key = tunnel.identity(folder)
            path = folder / 'tunnel.json'
            c = json.loads(path.read_text()) if path.exists() else {}
            local, peer = tunnel.addresses({'side': c.get('side','A')})
            present = tunnel.links()
            active = all(present.get(n, {}).get('ifalias') == 'network-labs:' + key for n in ('nl-gre','nl-wg'))
            observed = ''
            if active and c:
                try:
                    times = dict(line.split() for line in tunnel.cmd('wg', 'show', 'nl-wg', 'latest-handshakes').splitlines())
                    ts = int(times.get(c['peer_key'], 0))
                    observed = ('Dernier handshake : ' + datetime.fromtimestamp(ts,timezone.utc).strftime('%H:%M:%S UTC')
                                if ts else 'Handshake du pair en attente.')
                except (ValueError, OSError):
                    observed = 'Horodatage du handshake inaccessible.'
            content = f'''<h1>Ethernet entre deux sites</h1><p>GRETAP transporte les trames du lab. WireGuard chiffre la liaison entre les hôtes Linux.</p>
            <section class="flow"><strong>{h(c.get('bridge','nlbr0'))}<small>Bridge du lab</small></strong><i></i><strong>{local}<small>WireGuard local</small></strong><i></i><strong>{peer}<small>Pair distant</small></strong></section>
            <div class="grid"><section><h2>Configuration de ce site</h2><form method="post">{hidden}<label for="side">Site</label>
            <select id="side" name="side">''' + ''.join(f'<option {"selected" if v==c.get("side","A") else ""}>{v}</option>' for v in ('A','B')) + '</select>'
            content += field('bridge','Bridge dédié',c.get('bridge','nlbr0')) + field('address','IPv4 publique ou LAN du pair',c.get('address',''))
            content += field('port','Port UDP des deux sites',c.get('port',51820),'number') + field('peer_key','Clé publique du pair',c.get('peer_key',''))
            content += f'''<button>Enregistrer le profil</button></form></section><section><h2>Clé publique de ce site</h2><pre>{h(key)}</pre>
            <p>Transmettre cette clé à l’autre site. Chaque site génère sa propre clé privée.</p><h2>État sur cet hôte</h2>
            <span class="tag">{'Interfaces présentes' if active else 'Interfaces inactives'}</span>
            <p>{h(observed)}</p><p>{'Profil enregistré.' if c else 'Profil à renseigner.'} Le démarrage se fait sur chaque hôte depuis le terminal.</p>
            <pre>sudo python3 -m experiments.integrations --state {h(str(folder))} tunnel {'down' if active else 'up'}</pre></section></div>'''
        else:
            addr = desktop.target(folder)
            try:
                with urlopen('http://127.0.0.1:48281/guacamole/api/languages', timeout=2) as response:
                    ready = response.status == 200 and isinstance(json.load(response), (list, dict))
            except (ValueError, OSError):
                ready = False
            content = '<h1>Bureau Windows</h1><p>Session RDP via Apache Guacamole</p><section><h2>Poste distant</h2>'
            content += f'<p>{h(addr or "Aucun profil RDP configuré")} · Authentification NLA</p>'
            if ready and origin == '127.0.0.1:48282':
                content += '<iframe title="Apache Guacamole" src="/guacamole/"></iframe>'
            elif ready:
                content += '<a class="button" href="http://127.0.0.1:48282/rdp">Ouvrir via la passerelle locale</a>'
            else:
                content += '<span class="tag">Application Guacamole indisponible</span>'
            content += '</section>'
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        content = f'<p class="msg">{h(str(exc))}</p>'
    nav = ''.join(f'<a href="{url}" aria-current="{"page" if url==page else "false"}">{text}</a>' for url,text in PAGES.items())
    notice = f'<p class="msg">{h(message)}</p>' if message else ''
    return f'''<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{PAGES[page]} · Network LABS</title><style>{CSS}</style><header><b>Network LABS</b><span>Atelier expérimental</span></header>
    <main><nav>{nav}</nav>{notice}{content}</main></html>'''


def make_server(folder, guest):
    token = secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def allowed(self):
            if self.headers.get('Host') not in ('127.0.0.1:48280', '127.0.0.1:48282'):
                self.send_error(403)
                return False
            if self.path not in PAGES:
                self.send_error(404)
                return False
            return True

        def render(self, msg='', code=200):
            body = layer(folder, guest, token, self.path, self.headers['Host'], msg).encode()
            self.send_response(code)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Frame-Options','SAMEORIGIN')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.allowed():
                self.render()

        def do_POST(self):
            if not self.allowed():
                return
            try:
                size = int(self.headers.get('Content-Length',0))
                if not 0 < size <= 4096:
                    raise ValueError('Formulaire invalide.')
                form = parse_qs(self.rfile.read(size).decode(), strict_parsing=True, max_num_fields=8)
                if not secrets.compare_digest(form.pop('token', [''])[0], token):
                    self.send_error(403)
                    return
                if self.path == '/':
                    Access(folder,guest).set(None if 'sync' in form else int(form['vlan'][0]))
                elif self.path == '/tunnel':
                    c = tunnel.config(form['side'][0],form['bridge'][0],form['address'][0],form['peer_key'][0],int(form['port'][0]))
                    if c['peer_key'] == tunnel.identity(folder):
                        raise ValueError('La clé du pair doit être différente.')
                    tunnel.save(folder/'tunnel.json',json.dumps(c))
                else:
                    self.send_error(405)
                    return
            except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
                self.render(str(exc), 400)
                return
            self.send_response(303)
            self.send_header('Location',self.path)
            self.end_headers()

    return ThreadingHTTPServer(('127.0.0.1',48280),Handler)


def serve(folder, guest):
    with make_server(folder, guest) as server:
        server.serve_forever()

def open_from_workbench():
    import errno
    import threading
    import webbrowser
    folder = Path(os.environ.get('NL_INTEGRATION_STATE', '~/.local/state/network-labs-integrations')).expanduser().resolve()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        server = make_server(folder, os.environ.get('NL_SWITCH_VSOCK'))
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
    else:
        # Stay usable without sysrepo installed: the tunnel and RDP have their own dependencies.
        try:
            Access(folder).init()
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
        threading.Thread(target=server.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:48280/'
    try:
        with urlopen('http://127.0.0.1:48282/', timeout=1) as gateway:
            if 'Atelier expérimental'.encode() in gateway.read(16384):
                url = 'http://127.0.0.1:48282/'
    except OSError:
        pass
    webbrowser.open(url)
