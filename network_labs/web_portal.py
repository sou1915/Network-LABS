"""Loopback-only management pages. A supplied dispatcher must serialize access without Tk."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,urlencode
import json,re,secrets,threading,queue,webbrowser
from .web_api import DeviceAPI,Conflict

class WebPortal:
    def __init__(self,app,*,api=None,native=False,dispatch=None):
        self.app=app;self.api=api if api is not None else DeviceAPI(app);self.token=secrets.token_urlsafe(32)
        self.jobs=queue.Queue();self.closed=False;self.job=None
        portal=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def respond(self,status,data,kind='application/json; charset=utf-8'):
                raw=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode()
                self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(raw)))
                self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer')
                self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY')
                self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
                self.end_headers()
                try:self.wfile.write(raw)
                except (BrokenPipeError,ConnectionResetError):pass
            def allowed_host(self):
                return self.headers.get('Host')==portal.host
            def authenticated(self):
                return secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+portal.token)
            def do_GET(self):
                if not self.allowed_host():return self.respond(403,{'error':'Host refusé.'})
                parsed=urlsplit(self.path)
                if parsed.path=='/':
                    return self.respond(200,Path(__file__).with_name('native_device_web.html' if native else 'device_web.html').read_bytes(),'text/html; charset=utf-8')
                if parsed.path in ('/device_faces.css','/device_faces.js','/fortios_policy.js','/fortios_policy.css'):
                    kind='text/css' if parsed.path.endswith('.css') else 'text/javascript'
                    return self.respond(200,Path(__file__).with_name(parsed.path[1:]).read_bytes(),kind+'; charset=utf-8')
                if native and parsed.path.startswith('/devices/'):
                    # Device drawings rendered by tools/render_device_art.py; names are checked, never joined blindly.
                    name=parsed.path[len('/devices/'):]
                    folder=Path(__file__).parent.joinpath('appliances/assets/devices')
                    if not re.fullmatch(r'[a-z]+(-[a-z]+)?@\d{2,3}\.png',name) or not (folder/name).is_file():
                        return self.respond(404,{'error':'Image absente.'})
                    return self.respond(200,(folder/name).read_bytes(),'image/png')
                scripts=('/native_options.js','/native_switch_options.js','/native_device_view.js','/native_fortios.js','/native_vendor.js',
                         '/native_products.js','/native_products_more.js','/native_products_hosts.js','/native_products_bsd.js',
                         '/native_windows_icons.js','/native_products_windows.js','/native_products_linux.js',
                         '/native_desktop.js','/native_simple.js')
                if native and parsed.path in scripts:
                    return self.respond(200,Path(__file__).with_name(parsed.path[1:]).read_bytes(),'text/javascript; charset=utf-8')
                if native and parsed.path=='/InterVariable.ttf':
                    return self.respond(200,Path(__file__).parent.joinpath('appliances/assets/InterVariable.ttf').read_bytes(),'font/ttf')
                if native and parsed.path in ('/Selawik-Regular.woff2','/Selawik-Semibold.woff2','/Selawik-Semilight.woff2',
                                              '/CascadiaMono-Regular.woff2'):  # the Windows pages: their text and their terminal
                    return self.respond(200,Path(__file__).parent.joinpath('appliances/assets'+parsed.path).read_bytes(),'font/woff2')
                if native and parsed.path.startswith('/ui/'):
                    # pfSense's and OPNsense's own stylesheets, their fonts and Font Awesome, the Linux desktops' icons, fonts and
                    # wallpapers: names are checked, never joined blindly.
                    found=re.fullmatch(r'/ui/(pfsense|opnsense|fontawesome|linux)/((?:css/|webfonts/|yaru/|adwaita/|fonts/|walls/)?'
                                       r'[A-Za-z0-9_.-]+\.(css|woff2|png|svg|jpg|ttf|otf))',parsed.path)
                    folder=Path(__file__).parent.joinpath('appliances/assets')
                    if not found or '..' in parsed.path or not (folder/found.group(1)/found.group(2)).is_file():
                        return self.respond(404,{'error':'Fichier absent.'})
                    kind={'css':'text/css; charset=utf-8','woff2':'font/woff2','png':'image/png','svg':'image/svg+xml','jpg':'image/jpeg',
                          'ttf':'font/ttf','otf':'font/otf'}[found.group(3)]
                    return self.respond(200,(folder/found.group(1)/found.group(2)).read_bytes(),kind)
                if parsed.path=='/favicon.ico':return self.respond(204,b'','image/x-icon')
                if parsed.path!='/api/state':return self.respond(404,{'error':'Page absente.'})
                if not self.authenticated():return self.respond(401,{'error':'Session locale absente ou expirée.'})
                node=parse_qs(parsed.query).get('node',[''])[0]
                status, data = (dispatch or portal.submit)('state', {'node': node})
                self.respond(status, data)
            def do_POST(self):
                if not self.allowed_host() or self.headers.get('Origin',portal.origin)!=portal.origin:
                    return self.respond(403,{'error':'Origine refusée.'})
                if not self.authenticated():return self.respond(401,{'error':'Session locale absente ou expirée.'})
                parsed=urlsplit(self.path)
                if parsed.path not in ('/api/apply','/api/native','/api/test','/api/cli','/api/observe','/api/host_ip','/api/open_cli',
                                   '/api/route','/api/services','/api/browse','/api/syslog',
                                   '/api/host_command','/api/tftp'):
                    return self.respond(404,{'error':'Action absente.'})
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if length<=0:
                        return self.respond(400,{'error':'Requête vide : un objet JSON est attendu.'})
                    if length>262144:
                        return self.respond(413,{'error':'Requête trop volumineuse.'})
                    if self.headers.get('Content-Type','').split(';')[0]!='application/json':raise ValueError('JSON requis.')
                    data=json.loads(self.rfile.read(length))
                    if not isinstance(data,dict):raise ValueError('Objet JSON requis.')
                except (ValueError,UnicodeError) as error:
                    return self.respond(400,{'error':str(error)})
                except RecursionError:  # (JSON nested too deep for the parser)
                    return self.respond(400,{'error':'JSON trop imbriqué.'})
                status, data = (dispatch or portal.submit)(parsed.path.rsplit('/', 1)[1], data)
                self.respond(status, data)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.server.daemon_threads=True
        self.host='127.0.0.1:'+str(self.server.server_port);self.origin='http://'+self.host
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':.1},daemon=True);self.thread.start()
        if dispatch is None:
            self.job = app.root.after(20, self.poll)

    def url(self,node,page='overview'):return self.origin+'/#'+urlencode({'node':node,'token':self.token,'page':page})
    def open(self,node,page='overview'):
        url=self.url(node,page)
        threading.Thread(target=webbrowser.open,args=(url,),daemon=True).start()
        return url
    def submit(self,action,data):
        if self.closed:return 503,{'error':'Le logiciel a été fermé.'}
        job={'action':action,'data':data,'ready':threading.Event(),'cancelled':False}
        self.jobs.put(job)
        if not job['ready'].wait(8):
            job['cancelled']=True;return 503,{'error':'Le logiciel ne répond pas. Réessayer après actualisation.'}
        return job['result']
    def poll(self):
        self.job=None
        for _ in range(12):
            try:job=self.jobs.get_nowait()
            except queue.Empty:break
            if job['cancelled']:continue
            try:result=(200,self.api.dispatch(job['action'],job['data']))
            except Conflict as error:result=(409,{'error':str(error)})
            except (ValueError,KeyError,TypeError) as error:result=(400,{'error':str(error)})
            except Exception:result=(500,{'error':'Erreur interne du simulateur.'})
            job['result']=result;job['ready'].set()
        if not self.closed:self.job=self.app.root.after(20,self.poll)
    def close(self):
        if self.closed:return
        self.closed=True
        if self.job is not None:self.app.root.after_cancel(self.job);self.job=None
        while True:
            try:job=self.jobs.get_nowait()
            except queue.Empty:break
            job['result']=(503,{'error':'Le logiciel a été fermé.'});job['ready'].set()
        self.server.shutdown();self.server.server_close()
