"""Local-only Godot RTS preview bridge. Not a game service; no external binding.
Start manually with python -m tools.operation_demo. Copy the printed token into
Godot's RTS preview. Ctrl+C stops it. No production data is used.
"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
from time import monotonic
from pulsarark_lab.planetary_operations import Operation
from pulsarark_lab import tactical_groups, planetary_autopilot
from pulsarark_lab.rts_rules import SUPPORTED

class DemoSession:
    def __init__(self,ruleset=1):
        self.control_mode='manual'
        self.op=Operation(blocked=((8,9),(8,10),(8,11),(15,12),(15,13),(15,14)),ruleset=ruleset)
    def state(self):
        b=self.op
        return {**b.view('human'),'size':b.size,'blocked':sorted(b.blocked),'deposits':sorted(b.deposits),'capture':b.capture['human'],'control_mode':self.control_mode}
    def action(self,data):
        if not isinstance(data,dict):raise ValueError('object expected')
        action=data.get('action')
        b=self.op
        if action=='control' and set(data)=={'action','mode'}:
            if b.winner is not None or not isinstance(data['mode'],str) or data['mode'] not in planetary_autopilot.MODES:raise ValueError('invalid control mode')
            self.control_mode=data['mode'];return self.state()
        if self.control_mode=='auto':raise ValueError('take manual or assist control first')
        if action=='build' and set(data)=={'action','kind','pos'} and isinstance(data['kind'],str) and isinstance(data['pos'],list):
            b.build('human',data['kind'],tuple(data['pos']))
        elif action=='train' and set(data)=={'action','factory','kind'} and isinstance(data['factory'],str) and isinstance(data['kind'],str):
            b.train('human',data['factory'],data['kind'])
        elif action=='group' and set(data)=={'action','units','kind','target'}:
            target=tuple(data['target']) if isinstance(data['target'],list) else data['target']
            tactical_groups.apply(b,'human',data['units'],data['kind'],target)
        elif action=='command' and set(data)=={'action','unit','kind','target'} and isinstance(data['unit'],str) and isinstance(data['kind'],str):
            target=data['target']
            if isinstance(target,list):target=tuple(target)
            if target is None:
                if data['kind'] not in ('stop','hold','rally'):raise ValueError('invalid target')
            elif not isinstance(target,(str,tuple)):raise ValueError('invalid target')
            b.command('human',data['unit'],data['kind'],target)
        else:raise ValueError('invalid action')
        return self.state()
    def step(self):
        if self.op.winner is None:
            planetary_autopilot.apply(self.op,self.control_mode)
            self.op.android_turn();self.op.step()

class PreviewServer(HTTPServer):
    def __init__(self,port,token,session):
        self.token=token;self.session=session
        super().__init__(('127.0.0.1',port),Handler)
        self.timeout=0.1
    def get_request(self):
        sock,addr=super().get_request();sock.settimeout(1.0);return sock,addr

class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    def log_message(self,fmt,*args):pass
    def send_json(self,status,payload):
        body=json.dumps(payload,separators=(',',':'),ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def authorized(self):
        if not secrets.compare_digest(self.headers.get('X-Preview-Token','').encode('utf-8'),self.server.token.encode('utf-8')):
            self.send_json(403,{'error':'invalid preview token'});return False
        self.server.connected=True
        return True
    def do_GET(self):
        if not self.authorized():return
        if self.path!='/state':self.send_json(404,{'error':'unknown route'});return
        self.send_json(200,self.server.session.state())
    def do_POST(self):
        if not self.authorized():return
        if self.path!='/action':self.send_json(404,{'error':'unknown route'});return
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=4096:raise ValueError('request size')
            data=json.loads(self.rfile.read(n))
            out=self.server.session.action(data)
        except (ValueError,TypeError,KeyError,UnicodeError) as e:
            self.send_json(400,{'error':str(e)});return
        self.send_json(200,out)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8765);p.add_argument('--tick-seconds',type=float,default=0.6)
    p.add_argument('--ruleset',type=int,choices=SUPPORTED,default=1,help='2: armor/construction; 3: cargo; 4: tactical orders; 5: base services; 6: simultaneous traffic; 8: recon memory; 9: proven economic stalemate and explicit result (version 7 remains unavailable)')
    a=p.parse_args()
    if not 1024<=a.port<=65535 or not 0.2<=a.tick_seconds<=10:p.error('invalid port/tick')
    token=secrets.token_urlsafe(24)
    with PreviewServer(a.port,token,DemoSession(a.ruleset)) as server:
        print(f'PulsarArk local preview: http://127.0.0.1:{a.port}\nToken: {token}\nCtrl+C to stop.',flush=True)
        # Do not let the android advance before the operator connects.
        last=monotonic();start=False
        try:
            while True:
                server.handle_request()
                if not start:
                    start=getattr(server,'connected',False)
                    last=monotonic()
                now=monotonic()
                if start and now-last>=a.tick_seconds:
                    server.session.step();last=now
        except KeyboardInterrupt:pass
if __name__=='__main__':main()
