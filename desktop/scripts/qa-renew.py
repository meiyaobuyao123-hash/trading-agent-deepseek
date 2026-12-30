"""Follow simulated sale, expiry and renewal inside one packaged paper Broker; no application UI."""
from pathlib import Path
import contextlib, fcntl, json, os, re, select, sqlite3, subprocess, sys, time
from decimal import Decimal

if not __debug__:
    sys.exit(64)
os.umask(0o077)
root = Path(sys.argv[1]).resolve(strict=True)
assert re.fullmatch(r'/private/tmp/ma12\.[a-zA-Z0-9]{6}', str(root))
assert (root/'.moneyagent-local-v2').is_file() and (root.stat().st_mode & 511) == 448
site = Path(sys.argv[2]).resolve(strict=True)
here = Path(__file__).resolve().parent
rt = root/'installed/MoneyAgent.app/Contents/Resources/runtime'
helper = rt/'license-helper'
assert b'SIMULATE_WALL_MS' in helper.read_bytes()
assert b'SecItem' not in subprocess.check_output(['/usr/bin/nm','-u',helper])
bundle_node = rt/'node/bin/node'
broker = rt/'trading/pinned/public-broker.mjs'
# The same bundled qa-start.mjs fixture as qa-soak.py, including TypeScript dependencies.
seed = root/'seed.mjs'

def ticket(d, expected):
    r = subprocess.run([helper,d/'license'], input=b'{"op":"status"}', timeout=15,
                       env={'PATH':'/usr/bin:/bin'},capture_output=True,check=True)
    t = json.loads(r.stdout)
    assert t['state'] == expected
    return {k:t[k] for k in ('state','features','floor','deadline','offlineUntil','device')}

def safe_pipe():
    r,w = os.pipe()
    pair = [fcntl.fcntl(x,fcntl.F_DUPFD_CLOEXEC,32) for x in (r,w)]
    os.close(r)
    os.close(w)
    return pair

@contextlib.contextmanager
def start(d, initial):
    # Extra file descriptors are real anonymous pipes, just as in the packaged host.
    a,b = safe_pipe()
    c,e = safe_pipe()
    i,j = safe_pipe()
    o,p = safe_pipe()
    args = ['/usr/bin/sandbox-exec','-p','(version 1)(allow default)(deny network*)',
            str(bundle_node),'--import',str(here/'qa-egress.mjs'),'--import',str(here/'qa-feed.mjs'),str(broker),str(d)]
    file_actions=[(os.POSIX_SPAWN_DUP2,x,y) for x,y in [(a,3),(e,4),(i,0),(p,1)]]
    pid = os.posix_spawn(args[0],args,{'MONEYAGENT_TICKET':json.dumps(initial)},file_actions=file_actions)
    for fd in (a,e,i,p):
        os.close(fd)
    seq = 0
    def send(msg):
        buf = json.dumps(msg).encode()+b'\n'
        assert len(buf)<4096 and os.write(j,buf)==len(buf)
    def request(op,row=None,reject=False):
        nonlocal seq
        seq += 1
        req={'op':op}
        if row:
            req.update(id=row['id'], rev=row['rev'])
        send({'seq':seq,'input':req})
        reply=b''
        while not reply.endswith(b'\n'):
            assert select.select([o],[],[],15)[0], 'packaged Broker timeout'
            block=os.read(o,65536)
            assert block and len(reply)<1000000
            reply+=block
        result=json.loads(reply)
        assert result['seq']==seq and bool(result.get('error'))==reject, op
        if reject:
            assert '授权' in result['error']
        else:
            return result['result']
    def rows():
        return {x['id']:x for x in request('events')['items']}
    try:
        yield request,rows,lambda t:send({'host':'ticket','value':t})
    finally:
        for fd in (b,c,j,o):
            os.close(fd)
        assert os.waitpid(pid,0)[1]==0

def flow():
    directories = set(root.glob('run-sale-*'))
    sale = subprocess.Popen(['node','scripts/package-flow.ts',root,'--supervised'],cwd=site,
                            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
    def stage(event):
        while True:
            assert select.select([sale.stdout],[],[],30)[0],event
            line=sale.stdout.readline()
            assert line,event
            if line.startswith(b'PASS '):
                print('Step',line.decode().split()[1][:8],flush=True)
            if line.startswith(b'SYNC '):
                _,name,d=line.decode().split()
                assert name==event and re.fullmatch('run-sale-[a-zA-Z0-9_-]+',d)
                where=(root/d).resolve(strict=True)
                assert where.parent==root and where not in directories
                return where
    def proceed():
        assert sale.stdin.write(b'next\n')==5
    try:
        d=stage('active')
        (d/'runtime').mkdir(mode=0o700)
        subprocess.run([bundle_node,seed,d],env={},check=True,timeout=20)
        with start(d,ticket(d,'ACTIVE')) as (request,rows,update):
            # Wait for both a filled position and an alert from the isolated price feed.
            def count(tab):
                assert tab in ('alerts','fills')
                sql="select count(*) from inbox where id='watch' and msg like '%条件已满足%'" if tab=='alerts' else 'select count(*) from fills'
                with contextlib.closing(sqlite3.connect((d/'strategy/paper.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
                    return db.execute(sql).fetchone()[0]
            deadline=time.monotonic()+85
            while not count('alerts') and time.monotonic()<deadline:
                time.sleep(1)
            live=rows()
            assert count('alerts')>=1 and count('fills')>=1
            assert all(live[k]['state']=='运行中' for k in ('watch','grid'))
            position=live['grid']['paper']
            assert Decimal(position['qty'])>0 and Decimal(position['stop'])>0
            proceed()
            assert stage('expired')==d
            update(ticket(d,'EXPIRED_WINDDOWN'))
            frozen=rows()
            assert all(frozen[k]['state']=='已暂停' for k in ('watch','grid'))
            stopped=frozen['grid']['paper']
            assert stopped['stop']==position['stop'] and not stopped['orderCount']
            request('resume',frozen['grid'],reject=True)
            request('flatten',frozen['grid'])
            deadline=time.monotonic()+13
            while Decimal(rows()['grid']['paper']['qty']) and time.monotonic()<deadline:
                time.sleep(.5)
            assert not Decimal(rows()['grid']['paper']['qty'])
            fills=count('fills')
            proceed()
            assert stage('renewed')==d
            update(ticket(d,'ACTIVE'))
            time.sleep(6)
            after=rows()
            assert after['watch']['state']=='已暂停' and after['grid']['state']!='运行中'
            assert count('fills')==fills
            request('resume',after['watch'])
            assert rows()['watch']['state']=='运行中'
            # The last message closes the parent's end, so Node can release stdin.
            last,_ = sale.communicate(input=b'next\n',timeout=20)
            assert sale.returncode==0 and b'PASS guest renewal' in last and b'PASS 12 denial' in last
            print('PASS packaged Broker, alert, position, retained stop, resume denied, closed, renewed without restart, manual resume',flush=True)
    finally:
        sale.stdin.close()
        sale.stdout.close()
        try:
            sale.wait(timeout=20)
        except subprocess.TimeoutExpired:
            sale.terminate()
            sale.wait(timeout=5)
            raise

for _ in range(3):
    flow()
