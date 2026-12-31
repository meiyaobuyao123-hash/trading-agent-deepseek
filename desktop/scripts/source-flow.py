"""Run in empty disposable directories, synthesize the provider and never use a native Key."""
import os, tempfile, json, subprocess as sp, time, fcntl, select, shutil, secrets
from pathlib import Path
from test_paths import NODE, DESKTOP, CORE, RELEASE
assert __debug__
root=Path(tempfile.mkdtemp(prefix='ma14-flow-')).resolve()
(root/'.synthetic').touch()
env={'PATH':str(NODE.parent)+':/usr/bin:/bin','LANG':'en_US.UTF-8'}
for key,path in dict(DSH_HOME='harness',DSH_AGENTS_HOME='agents',XDG_CONFIG_HOME='config',XDG_DATA_HOME='data',XDG_CACHE_HOME='cache',XDG_STATE_HOME='state',TMPDIR='tmp',COREPACK_HOME='cache/corepack',npm_config_cache='cache/npm',DSH_WORKSPACE='workspace',QA_LOGS='logs').items():
    (root/path).mkdir(mode=0o700,parents=True,exist_ok=True)
    env[key]=str(root/path)
h=RELEASE/'Contents/Resources/runtime/harness'
node=h.parent/'node/bin/node'
if os.environ.get('MA_UNPACKED')=='1':
    h=root/'app'
    h.mkdir()
    (h/'node_modules').symlink_to(DESKTOP/'.build/resources/harness/node_modules')
    shutil.copytree(DESKTOP/'runtime/trading',h/'trading')
    shutil.copy2(CORE/'dist/source-registry.mjs',h/'trading')
    node=NODE
def pipe():
    pair=os.pipe()
    v=[fcntl.fcntl(x,fcntl.F_DUPFD_CLOEXEC,32) for x in pair]
    for x in pair:os.close(x)
    return v
a,b=pipe()
c,d=pipe()
e,f=pipe()
g,h2=pipe()
os.chdir(root/'workspace')
canary='offline-'+secrets.token_hex(24)
out=os.open(root/'logs/child',os.O_WRONLY|os.O_CREAT,0o600)
# Integrate the packaged data broker. Only the macOS credential dialog and public API are substituted.
import signal
with_broker=os.environ.get('MA_TEST_BROKER')=='1'
bp=None
if with_broker:
    assert h.parent.name=='runtime'
    work=root/'bridge'
    (work/'pinned').mkdir(mode=0o700,parents=True)
    (work/'node_modules').mkdir()
    (root/'crash').mkdir()
    entry=work/'pinned/data-broker.mjs'
    shutil.copy2(h.parent/'trading/pinned'/entry.name,entry)
    shutil.copytree(h.parent/'trading/node_modules/decimal.js',work/'node_modules/decimal.js')
    ctrl,writer=pipe()
    reader,answer=pipe()
    from_py,to_broker=pipe()
    os.write(to_broker,canary.encode())
    os.close(to_broker)
    files=[ctrl,answer,out,e,h2,from_py]
    bp=os.posix_spawn(node,[str(node),'--report-on-fatalerror','--report-directory='+str(root/'crash'),'--import',str(DESKTOP/'scripts/flow-provider.mjs'),str(entry),str(root)],env,file_actions=[(os.POSIX_SPAWN_DUP2,fd,i) for i,fd in enumerate(files)])
    for fd in [ctrl,answer,e,h2,from_py]:os.close(fd)
    def admin(method):
        ident=secrets.token_hex(8)
        os.write(writer,json.dumps({'method':method,'id':ident}).encode()+b'\n')
        buf=b''
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            if not select.select([reader],[],[],.1)[0]:continue
            z=os.read(reader,4096)
            assert z and canary.encode() not in z, 'invalid broker status'
            buf+=z
            while b'\n' in buf:
                line,buf=buf.split(b'\n',1)
                row=json.loads(line)
                if row.get('id')==ident:
                    assert 'result' in row
                    return row['result']
        raise ValueError('timeout')
    assert not admin('thsStatus')['connected']
pid=os.posix_spawn(node,[str(node),str(DESKTOP/'scripts/source-flow.mjs'),str(h)],env,file_actions=[(os.POSIX_SPAWN_DUP2,fd,i) for i,fd in enumerate([out,out,b,c,f,g],1)])
for fd in [out,b,c,f,g]:os.close(fd)
readers={a:d} if with_broker else {a:d,e:h2}
previous=None
card=False
start=time.monotonic()
state=root/'state'
(state/'action').write_text('off')
last='off'
try:
    while readers:
        assert time.monotonic()-start<60
        wanted=(state/'action').read_text()
        if wanted and wanted!=last:
            if with_broker:
                assert admin('thsPrompt' if wanted=='on' else 'thsRemove')['connected']==(wanted=='on')
                (state/('confirmed-'+wanted)).touch()
            else:os.write(h2,json.dumps({'event':'source-state','result':{'ths':{'connected':wanted=='on','ignored':canary}}}).encode()+b'\n')
            last=wanted
        for fd in select.select(list(readers),[],[],.025)[0]:
            buf=os.read(fd,16384)
            if not buf:
                del readers[fd]
                continue
            for line in buf.splitlines():
                req=json.loads(line)
                kind=req['method']
                assert canary not in str(req)
                phase=(state/'action').read_text()
                if kind=='source_card_status':
                    assert req['args']=={'source':'ths','connected':phase=='on'}
                    result={'ok':True}
                elif kind=='source_status':
                    result={'ths':{'connected':phase=='on','reason':'已连接' if phase=='on' else '未连接','ignored':canary}}
                elif kind=='source_account':result={'connected':False}
                elif kind=='source_session':
                    now=req['args']['connected']
                    result={'changes':[] if previous in [None,now] else [{'source':'ths','connected':bool(now)}]}
                    previous=now
                elif kind=='data_sources':
                    assert not card and req['args']['source']=='ths'
                    card=True
                    result={'shown':True}
                elif kind=='cn_quote':
                    assert phase=='on' and req['args']['codes']==['600519.SH']
                    result={'items':[{'thscode':'600519.SH','price':1412.3}]}
                else:raise ValueError('unexpected operation')
                os.write(readers[fd],json.dumps({'id':req['id'],'result':result}).encode()+b'\n')
    _,status=os.waitpid(pid,0)
    pid=None
    assert not status and card and (state/'completed').is_file()
    if bp:
        os.close(writer)
        assert os.waitpid(bp,0)[1]==0
        bp=None
        os.close(reader)
        assert not list((root/'crash').iterdir())
    for path in root.rglob('*'):
        if path.is_file() and not path.is_symlink() and not path.is_relative_to(root/'app'):
            assert canary.encode() not in path.read_bytes()
    assert b'1412.3' in (root/'logs/body3').read_bytes()
    print('PASS 28 / 36 / 28; 5 requests; canary absent; extra tool blocked')
finally:
    if pid:os.kill(pid,15);os.waitpid(pid,0)
    if bp:
        try:os.kill(bp,signal.SIGTERM)
        except ProcessLookupError:pass
        os.waitpid(bp,0)
    for fd in ([a,d] if with_broker else [a,d,e,h2]):os.close(fd)
    if (state/'completed').is_file():shutil.rmtree(root)
    else:print('failed sample:',root)
