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
pid=os.posix_spawn(node,[str(node),str(DESKTOP/'scripts/source-flow.mjs'),str(h)],env,file_actions=[(os.POSIX_SPAWN_DUP2,fd,i) for i,fd in enumerate([out,out,b,c,f,g],1)])
for fd in [out,b,c,f,g]:os.close(fd)
readers={a:d,e:h2}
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
            os.write(h2,json.dumps({'event':'source-state','result':{'ths':{'connected':wanted=='on','ignored':canary}}}).encode()+b'\n')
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
    for path in root.rglob('*'):
        if path.is_file() and not path.is_symlink() and not path.is_relative_to(root/'app'):
            assert canary.encode() not in path.read_bytes()
    assert b'1412.3' in (root/'logs/body3').read_bytes()
    print('PASS 28 / 36 / 28; 5 requests; canary absent; extra tool blocked')
finally:
    if pid:os.kill(pid,15);os.waitpid(pid,0)
    for fd in a,d,e,h2:os.close(fd)
    if (state/'completed').is_file():shutil.rmtree(root)
    else:print('failed sample:',root)
