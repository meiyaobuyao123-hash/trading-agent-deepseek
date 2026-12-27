"""A2.6. Never run the release app. Use a new checked pair of owned roots per case."""
import importlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess as sp
import sys
import time
from test_paths import Runs, DESKTOP, BROKER, NODE, checked_run, receipt, test_app,metadata_digest

if not __debug__:
    raise SystemExit('断言不可关闭')
base=importlib.import_module('test-isolation')
def children(proc):
    rows=sp.check_output(['/bin/ps','-axo','pid=,ppid=,comm='],text=True).splitlines()
    return {int(c[0]) for row in rows if len(c:=row.strip().split(None,2))==3
            and c[1]==str(proc.pid) and c[2].endswith('/node')}

def free(port):
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        probe.bind(('127.0.0.1',port))

def run(mode):
    before=metadata_digest()
    runs=Runs()
    binary=test_app()
    brand=importlib.import_module('check-brand')
    assets=binary.parents[1]/'Resources/runtime'
    brand.verify_exchange_helper(assets)
    brand.market_inventory(assets/'harness')
    test=checked_run(runs.app,fresh=True)
    free(3190)
    with socket.socket() as holder:
        if mode=='busy':
            # Match free() for sockets in TIME_WAIT after the previous test.
            # No SO_REUSEPORT. A live listener must still make bind/listen fail.
            holder.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            holder.bind(('127.0.0.1',3190));holder.listen()
        left,right=socket.socketpair()
        env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LANG':'en_US.UTF-8','TMPDIR':str(runs.data),
             'DSH_TEST_OWNER':runs.marker,'DSH_TEST_ACTION':'dual','DSH_TEST_PIPE':str(right.fileno())}
        process=sp.Popen([binary,'--m1-test-data='+str(test),'--m1-test-broker='+str(BROKER)],
              cwd=runs.data,env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,pass_fds=(right.fileno(),),start_new_session=True)
        right.close()
        pids=set()
        try:
            for _ in range(900):
                if process.poll() is not None:raise RuntimeError('isolated app exited early')
                if list((test/'runtime').glob('launch-*.json')):break
                time.sleep(.1)
            assert receipt(checked_run(test))==runs.marker
            desc,=(test/'runtime').glob('launch-*.json')
            meta=json.loads(desc.read_bytes())
            port=meta['port']
            assert port not in (0,3080,3090,3190)
            assert meta['workspace']==str(test/'workspace')
            time.sleep(1)
            pids=children(process)
            status=json.loads((test/'runtime/pipe-status.json').read_bytes())
            print('隔离 PTY 探针',status['exitCode'],status['signal'],status['verdict'],flush=True)
            assert json.loads((test/'runtime/pipe-check.json').read_bytes())=={'child':True,'pty':True},'行情管道隔离未通过'
            print('子进程和 PTY 未继承行情管道',flush=True)
            assert meta['pid'] in pids and len(pids)>=(4 if mode=='busy' else 5)
            env.update(DSH_TEST_RUN=str(runs.data),DSH_TEST_APP_RUN=str(test),DSH_TEST_PIPE=str(left.fileno()))
            result=sp.run([NODE,DESKTOP/'scripts/portal-flow.mjs',mode,str(port)],env=env,
                cwd=runs.data,pass_fds=(left.fileno(),),stdin=sp.DEVNULL,stderr=sp.DEVNULL,timeout=2300 if mode=='clock' else 860)
            assert process.wait(timeout=20)==0,'退出失败'
            assert not (test/'runtime/unexpected-egress').exists(),'拒绝外发'
            assert result.returncode==0,'流程未通过'
            assert not any(p.is_file() and 'session-search' in p.parts for p in test.rglob('*')), '会话搜索索引落盘'
            if mode=='all':
                routes=json.loads((test/'runtime/synthetic-routes.json').read_bytes())
                assert set(routes)=={'chat','title','models'} and routes['chat']>=2
                print('合成出口计数',routes,flush=True)
            if mode=='all':
                out=DESKTOP/'.build/portal-proof'
                out.mkdir(exist_ok=True)
                for source in (runs.data,test/'runtime'):
                    for image in source.glob('snap-*.png'):
                        shutil.copyfile(image,out/(('mac-' if source!=runs.data else 'web-')+image.name[5:]))
        finally:
            left.close()
            if process.poll() is None:
                print('退出诊断',[(n,(test/'runtime'/n).exists()) for n in ('continue','quit-active','quit-unhandled')],flush=True)
                process.terminate()
                process.wait(timeout=12)
            for _ in range(50):
                if not pids.intersection({int(x) for x in sp.check_output(['/bin/ps','-axo','pid='],text=True).split()}):break
                time.sleep(.1)
            for pid in pids:
                try:os.kill(pid,0)
                except ProcessLookupError:continue
                raise RuntimeError('子进程未退出')
            if 'port' in locals():free(port)
            if mode!='busy':free(3190)
            print('回收检查',mode,len(pids),'Node 子进程，端口已释放（占用用例保留模拟服务）',flush=True)
            after=metadata_digest()
            if before is None or after is None:print('正式版运行中，未比较',flush=True)
            elif before!=after:raise RuntimeError('不一致')
            else:print('一致',flush=True)
            base.security(runs)
            if sys.exc_info()[0] is not None:runs.retain_failure()
    runs.clean_success()

def verify_build_gate():
    cmd=[sys.executable,'-B',DESKTOP/'scripts/build.py']
    sp.run([*cmd,'--check-only'],cwd=DESKTOP,check=True)
    negative=sp.run([*cmd,'--negative-method'],cwd=DESKTOP,capture_output=True,text=True)
    assert negative.returncode!=0 and '网页入口清单与宿主不一致' in negative.stderr
    print('构建反例删除 refresh，退出码',negative.returncode,flush=True)

verify_build_gate()
for case in sys.argv[1:] or ['all','busy','clock']:
    assert case in ('all','busy','clock')
    run(case)
