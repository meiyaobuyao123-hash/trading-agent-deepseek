"""Drive only the compiled brokers and a throwaway local SQLite directory."""
import os, select, fcntl, json, sqlite3, sys, shutil, tempfile, urllib.parse, signal, time
from pathlib import Path

if not __debug__:
    sys.exit(64)
root=Path(__file__).resolve().parents[1]
current=json.loads((root/'package.json').read_text())['version']
baseline=json.loads((root/'scripts/previous-release.json').read_text())['version']
if len(sys.argv)>1:
    assert sys.argv[1:] in (['0.11.0'],['0.10.0'])
    baseline=sys.argv[1]
assert current.startswith('0.') and baseline.startswith('0.')
folder='MoneyAgent.app/Contents/Resources/runtime/trading/pinned/public-broker.mjs'
prior=root/'dist'/baseline/folder
after=root/'target/aarch64-apple-darwin/release/bundle/macos'/folder
assert prior.is_file() and after.is_file()
node=shutil.which('node')
stub='globalThis.fetch=async()=>{throw Error("no network")};globalThis.WebSocket=class {constructor(){throw Error("no socket")}}'
def pipe():
    pair=os.pipe()
    high=tuple(fcntl.fcntl(fd,fcntl.F_DUPFD_CLOEXEC,20) for fd in pair)
    for fd in pair:os.close(fd)
    return high

def run(entry,base,draft=None):
    req,tx=pipe()
    rx,res=pipe()
    control,shutdown=pipe()
    pid=os.posix_spawn(node,[node,'--import','data:text/javascript,'+urllib.parse.quote(stub),str(entry),str(base)],{},
        file_actions=[(os.POSIX_SPAWN_DUP2,src,dest) for src,dest in [(req,3),(res,4),(control,0)]])
    for fd in req,res,control:os.close(fd)
    reader=os.fdopen(rx,'rb',buffering=0)
    def call(method,args,line):
        packet={'id':'verify','method':method,'args':{'session':'upgrade-test','lines':[line],'args':args}}
        os.write(tx,json.dumps(packet).encode()+b'\n')
        assert select.select([rx],[],[],8)[0],'timeout'
        data=reader.readline(16385)
        assert data.endswith(b'\n') and len(data)<=16384,'frame'
        v=json.loads(data).get('result') or {}
        assert v.get('ok') and v.get('state') and v.get('next'),(method,v.get('state'))
        return v
    try:
        if draft is None:
            v=call('draft_order',{'symbol':'ETH','market':'perp'},'想看一个 ETH 模拟单草稿')
            assert v['missing'] and v['state']=='缺少信息'
            return v['id']
        state=call('strategy_status',{},'看看我的草稿')
        assert any(r.get('id')==draft for r in state.get('items',[]))
        call('draft_discard',{'draftId':draft},'请取消这份草稿')
    finally:
        reader.close()
        os.close(tx)
        os.close(shutdown)
        for _ in range(100):
            got,code=os.waitpid(pid,os.WNOHANG)
            if got:
                assert code==0
                break
            time.sleep(.05)
        else:
            os.kill(pid,signal.SIGTERM)
            os.waitpid(pid,0)
            raise AssertionError('子进程未退出')
def revision(db):
    c=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)
    try:
        assert c.execute('PRAGMA quick_check').fetchone()[0]=='ok'
        return c.execute('PRAGMA user_version').fetchone()[0]
    finally:c.close()
with tempfile.TemporaryDirectory(prefix='ma-upgrade-',dir=root/'.build') as path:
    base=Path(path).resolve()
    draft=run(prior,base)
    db=base/'strategy/paper.sqlite'
    first=revision(db)
    run(after,base,draft)
    last=revision(db)
    assert last>=first
    if first<last:
        backup=next(db.parent.glob('snapshot-before-*.sqlite'))
        assert revision(backup)==first
        rollback=base/'rollback'
        (rollback/'strategy').mkdir(mode=0o700,parents=True)
        shutil.copy(backup,rollback/'strategy/paper.sqlite')
        run(prior,rollback,draft)
    print('Synthetic draft resumed:',baseline,current,'schema',first,last,'rollback' if first!=last else 'unchanged')
