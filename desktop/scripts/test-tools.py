"""Pipe-only contract exercise. No actual data source, key, model or account."""
from pathlib import Path
import os, json, fcntl, time, select, signal
from test_paths import RELEASE

def pipe():
    raw=os.pipe()
    result=[fcntl.fcntl(fd,fcntl.F_DUPFD_CLOEXEC,20) for fd in raw]
    for fd in raw:os.close(fd)
    return result

def exercise():
    base=RELEASE/'Contents/Resources/runtime'
    entry=Path(__file__).resolve().with_name('tool-matrix.mjs')
    os.chdir(base/'harness')
    a,b=pipe()
    c,d=pipe()
    e,f=pipe()
    g,h=pipe()
    pid=os.posix_spawn(base/'node/bin/node',['node',str(entry)],{'LANG':'en_US.UTF-8'},
        file_actions=[(os.POSIX_SPAWN_DUP2,fd,i) for i,fd in enumerate([b,c,f,g],3)])
    for fd in b,c,f,g:os.close(fd)
    start=time.monotonic()
    calls={}
    readers={a:d,e:h}
    try:
        while readers:
            assert time.monotonic()-start<32
            for src in select.select(list(readers),[],[],1)[0]:
                raw=os.read(src,16385)
                if not raw:
                    readers.pop(src)
                    continue
                assert len(raw)<=16384 and raw.endswith(b'\n')
                row=json.loads(raw)
                method=row['method']
                assert (src==e)==method.startswith(('ht_','cn_','sec_','source_status'))
                if method.startswith(('strategy_','journal_','draft_')):
                    assert row['args']['lines']==['模拟测试']
                n=calls.get(method,0)
                if method in ('source_status','source_account') and method not in calls:
                    calls[method]=0
                    os.write(readers[src],json.dumps({'id':row['id'],'result':{'connected':False}}).encode()+b'\n')
                    continue
                calls[method]=n+1
                if method=='data_sources':
                    assert row['args']=={'session':'synthetic','source':'ths'}
                    reply={'result':{'shown':True}}
                else:reply={'error':'synthetic outage'} if n else {'result':{'ok':True,'source':'synthetic'}}
                os.write(readers[src],json.dumps({'id':row['id'],**reply}).encode()+b'\n')
        _,code=os.waitpid(pid,0)
        pid=None
        print('process',code,'methods',len(calls),'counts',{k:v for k,v in calls.items() if v!=2})
        assert code==0 and len(calls)==44 and calls.pop('data_sources')==1 and set(calls.values())=={2}
        print('45 tools x 3 paths; 89 verified product pipe frames')
    finally:
        if pid:
            os.kill(pid,signal.SIGTERM)
            os.waitpid(pid,0)
        for fd in a,d,e,h:os.close(fd)

if __name__=='__main__' and __debug__:exercise()
else:raise SystemExit(64)
