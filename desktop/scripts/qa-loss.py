"""Drop 30% of complete signed replies in a loopback datagram relay. No system network changes."""
from pathlib import Path
import base64
from http.server import HTTPServer, BaseHTTPRequestHandler
import http.client, os, sys, socket, subprocess, threading, tempfile, random, re, json, time
from contextlib import closing

if not __debug__:
    sys.exit(64)
os.umask(0o077)
root = Path(sys.argv[1]).resolve(strict=True)
assert re.fullmatch(r'/private/tmp/ma12\.[A-Za-z0-9]{6}', str(root))
assert root.stat().st_mode & 511 == 448 and (root/'.moneyagent-local-v2').is_file()
desktop = Path(__file__).resolve().parents[1]
site = Path(sys.argv[2]).resolve(strict=True)
loop = '127.0.0.1'

def check_once(prog, state, op='check', now=None):
    env={'PATH':'/usr/bin:/bin'}
    if now is not None:
        env['SIMULATE_WALL_MS']=str(now)
    p = subprocess.run([prog, state], input=json.dumps({'op':op}).encode(), capture_output=True,
                       env=env, timeout=15)
    assert p.returncode == 0
    return json.loads(p.stdout)

class Faults(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        assert self.path == '/api/check'
        n = int(self.headers['Content-Length'])
        assert 0 < n <= 4096
        if self.server.replay:
            self.rfile.read(n)
            self.send_response(200)
            self.send_header('Content-Length',str(len(self.server.saved)))
            self.end_headers()
            self.wfile.write(self.server.saved)
            self.server.replays+=1
            return
        with closing(http.client.HTTPConnection(loop, 41871, timeout=5)) as mock:
            mock.request('POST', self.path, self.rfile.read(n), {'Content-Type':'application/json'})
            r = mock.getresponse()
            body = r.read(16385)
            assert r.status == 200 and 0 < len(body) <= 16384
        # Exactly one loopback datagram per response, no fragmentation on macOS lo0.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx:
            for s in (tx,rx):
                s.bind((loop,0))
                s.settimeout(2)
            tx.connect(rx.getsockname())
            rx.connect(tx.getsockname())
            assert tx.send(body) == len(body)
            delivered = rx.recv(16385)
            assert delivered == body
        self.server.saved = delivered
        self.server.observed += 1
        if self.server.drop:
            self.server.lost += 1
            self.close_connection = True
            return
        self.send_response(200)
        self.send_header('Content-Length', str(len(delivered)))
        self.end_headers()
        self.wfile.write(delivered)

with HTTPServer((loop, 0), Faults) as relay, tempfile.TemporaryDirectory(dir=root) as scratch:
    # Test compilation changes the port only. Secret storage is a disposable fixture.
    tmp = Path(scratch)
    src = (desktop/'license/License.swift').read_text()
    assert src.count('127.0.0.1:41871') == 1
    helper = tmp/'test-relay'
    (tmp/'License.swift').write_text(src.replace('127.0.0.1:41871', f'127.0.0.1:{relay.server_port}'))
    subprocess.run(['xcrun','swiftc','-parse-as-library','-D','FIXTURE','-module-cache-path',desktop/'.build/clang',
                    tmp/'License.swift',desktop/'.build/TestPins.swift','-o',helper],check=True)
    symbols = subprocess.check_output(['/usr/bin/nm','-u',helper])
    assert b'SecItem' not in symbols and b'IORegistryEntryCreateCFProperty' not in symbols
    t = threading.Thread(target=relay.serve_forever, daemon=True)
    t.start()
    try:
        for i in range(3):
            if i:
                time.sleep(65)  # stay under the website's shared loopback limit
            # Fresh simulated purchase. Never rebind the annual credential used for the endurance test.
            prev = set(root.glob('run-sale-*'))
            flow = subprocess.run(['node','scripts/package-flow.ts',root],cwd=site,capture_output=True,timeout=45)
            assert flow.returncode == 0 and b'PASS 12' in flow.stdout
            created = set(root.glob('run-sale-*')) - prev
            assert len(created)==1
            state = created.pop()/'license'
            assert state.resolve(strict=True).parent.parent == root
            relay.replay = False
            relay.observed = relay.lost = relay.replays = 0
            seed = 20261230 + i
            missing = set(random.Random(seed).sample(range(10),3))
            for step in range(11):
                relay.drop = step in missing
                result = check_once(helper,state)
                assert result['state']=='ACTIVE' and result['online'] == (not relay.drop)
                assert relay.observed == step+1
                if step==9:
                    assert relay.lost==3
            assert result['online'] and relay.observed==11
            print('PASS',seed,'3/10 reply datagrams discarded, 7 verified, 3 cached, fresh check recovered',flush=True)
            # Only the newly minted fixtures. Deliver an earlier genuine reply to a new check.
            # A previous nonce must never undo the already observed deadline.
            deadline = result['deadline']
            assert check_once(helper,state,'status',deadline-1000)['state']!='EXPIRED_WINDDOWN'
            assert check_once(helper,state,'status',deadline)['state']=='EXPIRED_WINDDOWN'
            relay.replay = True
            rejected = check_once(helper,state)
            assert relay.replays == 1 and not rejected['online'] and rejected['state']=='EXPIRED_WINDDOWN'
            assert check_once(helper,state,'status',deadline-120000)['state']=='EXPIRED_WINDDOWN'
            paths=[x for x in state.iterdir() if x.name=='pass.json' or re.fullmatch('[a-f0-9]{32}-pass', x.name)]
            assert len(paths)==2
            for path in paths:
                assert path.is_file() and not path.is_symlink() and path.stat().st_nlink==1
                record=json.loads(path.read_bytes())
                lease=json.loads(base64.urlsafe_b64decode(record['envelope']['data']+'==='))
                assert lease['expires_at']*1000==deadline
                lease['expires_at']+=86400
                record['envelope']['data']=base64.urlsafe_b64encode(json.dumps(lease).encode()).decode().rstrip('=')
                path.write_text(json.dumps(record))
            invalid = check_once(helper,state,'status')
            assert invalid['state']=='UNACTIVATED' and invalid['recoverable']
            relay.replay = False
            restored = check_once(helper,state)
            assert restored['online'] and restored['state']=='ACTIVE' and restored['deadline']==deadline
            print('PASS expiry boundary, old reply refused, time rollback, changed deadlines refused, valid server recovery',flush=True)
    finally:
        relay.shutdown()
        t.join(3)
