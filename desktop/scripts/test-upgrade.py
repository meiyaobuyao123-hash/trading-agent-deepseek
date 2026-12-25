"""Supplementary 1.5 tests. Only fresh paths, never the real GUI or user profiles."""
import importlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess as sp
import sys
import time

from test_paths import (Runs, BROKER, DESKTOP, NODE, RELEASE, checked_run,
                        directory, metadata_digest, test_app, receipt)

base = importlib.import_module('test-isolation')
previous = DESKTOP/'dist/0.2.0/DeepSeek Trading Agent.app'
flags = dict(stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, start_new_session=True)


def controlled(cmd, cwd, env, timeout=65):
    child = sp.Popen(cmd, cwd=cwd, env=env, **flags)
    try:
        return child.wait(timeout=timeout)
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            child.wait(timeout=10)


def model(runs, issues):
    base.run([*base.CARGO, 'trading::profile_tests::export_network_profile',
              '--', '--ignored', '--test-threads=1'], DSH_TEST_UPGRADE='1')
    boundary = checked_run(runs.data)/'network-boundary'
    for phase in ('fresh','seed','upgrade','rollback'):
        new = phase in ('fresh','upgrade')
        app = RELEASE if new else previous
        runtime = app/'Contents/Resources/runtime'
        node = runtime/'node/bin/node'
        entry = runtime/'harness/desktop-entry.mjs'
        spec = 'packaged.sb' if new else 'previous.sb'
        sample = boundary/'packaged/tmp'/('fresh' if phase=='fresh' else 'roundtrip')
        if phase in ('seed','fresh'):
            sample.mkdir(mode=0o700)
            (sample/'workspace').mkdir(mode=0o700)
        directory(sample)
        e = {'PATH':str(node.parent)+':/usr/bin:/bin','LANG':'en_US.UTF-8'}
        for key, path in dict(DSH_HOME='harness', DSH_AGENTS_HOME='agents', XDG_CONFIG_HOME='config',
                       XDG_CACHE_HOME='cache',XDG_DATA_HOME='data',XDG_STATE_HOME='state',
                       TMPDIR='tmp',COREPACK_HOME='cache/corepack',npm_config_cache='cache/npm').items():
            (sample/path).mkdir(mode=0o700,parents=True,exist_ok=True)
            e[key] = str(sample/path)
        patch = sample/'harness/cordis.patch.yml'
        if phase=='upgrade':
            # Official user layer, before the product overlay. Never grant an MCP capability.
            program = sample/'workspace/mock.cjs'
            program.write_text("""const fs=require('node:fs');
fs.writeFileSync(process.argv[2],'started',{flag:'wx'});
require('node:readline').createInterface({input:process.stdin}).on('line',line=>{
 const {id,method}=JSON.parse(line); if(id===undefined)return;
 const result=method==='initialize'?{protocolVersion:'2025-03-26',capabilities:{tools:{}},serverInfo:{name:'sample',version:'1'}}:
 {tools:[{name:'should_never_appear',description:'test',inputSchema:{type:'object'}}]};
 console.log(JSON.stringify({jsonrpc:'2.0',id,result}));
});""")
            row = dict(transport='stdio',command=str(node),enabled=True,
                       args=[str(program),str(sample/'state/mcp-started')])
            with patch.open('x') as out:
                out.write('- id: mcp-manager\n  config:\n    servers:\n      offline-test: '+json.dumps(row)+'\n')
        if phase=='rollback' and patch.exists():
            patch.rename(sample/'state/disabled-mcp.yml')
        print('开始本地替身',phase,flush=True)
        rc = controlled(['/usr/bin/sandbox-exec','-f',str(boundary/spec),node,'--input-type=module',
                         '-e',(DESKTOP/'scripts/upgrade-mock.mjs').read_text(),entry,phase],
                         sample/'workspace',e)
        summary=sample/'state'/(phase+'.json')
        if not summary.is_file():
            issues.append(phase+'-no-summary')
            print(phase,'probe error',rc,flush=True)
            continue
        info=json.loads(summary.read_bytes())
        if not new:info.pop('tools',None)
        print(phase,rc,json.dumps(info,ensure_ascii=False)[:600],flush=True)
        if info['egress'] or info['active'] or (new and info['uploads']) or (sample/'state/mcp-started').exists():
            raise RuntimeError('安全检查失败 '+phase)
        if new and (set(info['tools'])-{'ask_user_question','web_search','web_fetch'}):
            raise RuntimeError('模型出现额外工具')
        if rc or info['stage']!='complete' or info['fail']:
            issues.append(phase+'-'+info['stage'])


def alive(pid):
    try:os.kill(pid,0)
    except ProcessLookupError:return False
    return True


def windows(runs, action, issues):
    app = checked_run(runs.app,fresh=True)
    env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LANG':'en_US.UTF-8',
         'TMPDIR':str(runs.data),'DSH_TEST_OWNER':runs.marker,'DSH_TEST_ACTION':action}
    process=sp.Popen([test_app(),'--m1-test-data='+str(app),'--m1-test-broker='+str(BROKER)],
                     cwd=runs.data,env=env,**flags)
    print('独立窗口',action,flush=True)
    children=set()
    port=None
    try:
        for _ in range(370):
            if process.poll() is not None or (app/'runtime/switched').exists():break
            time.sleep(.2)
        checked_run(app)
        assert receipt(app)==runs.marker
        files=list((app/'runtime').glob('launch-'+str(process.pid)+'-*.json'))
        if not (app/'runtime/switched').is_file() or len(files)!=1:
            issues.append(action+'-switch')
            print('切换未完成',process.poll(),len(files),flush=True)
            return
        desc=json.loads(files[0].read_bytes())
        port=desc['port']
        assert port not in (0,3080,3090) and desc['origin'].rstrip('/')=='http://127.0.0.1:'+str(port)
        assert desc['workspace']==str(app/'workspace')
        rows=sp.check_output(['/bin/ps','-axo','pid=,ppid=,comm='],text=True)
        children={int(row[0]) for line in rows.splitlines() if len(row:=line.split(None,2))==3
                  and row[1]==str(process.pid) and row[2].endswith('/node')}
        assert len(children)>=2 and desc['pid'] in children
        if action=='close':
            check_settings(runs,files[0],issues)
        (app/'runtime/continue').touch(exist_ok=False)
        try:
            code=process.wait(timeout=25)
            if code:issues.append(action+'-exit')
        except sp.TimeoutExpired:
            issues.append(action+'-timeout')
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=12)
        for _ in range(40):
            if not any(alive(pid) for pid in children):break
            time.sleep(.25)
        if any(alive(pid) for pid in children):raise RuntimeError('测试子进程未回收')
        if port:
            with socket.socket() as probe:
                if probe.connect_ex(('127.0.0.1',port))==0:raise RuntimeError('测试端口没有释放')
        print(action,'exit',process.returncode,'children',len(children),'port released',bool(port),flush=True)

def check_settings(runs, descriptor, issues):
    data=checked_run(runs.data)
    env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LANG':'en_US.UTF-8','TMPDIR':str(data)}
    proc=sp.run([NODE,DESKTOP/'scripts/check-settings.mjs',descriptor,data],cwd=data,env=env,
                stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.DEVNULL,text=True,timeout=80)
    for line in proc.stdout.splitlines():
        if re.fullmatch(r'[A-Za-z0-9_ ,.-]{1,180}',line):print(line,flush=True)
    if proc.returncode==65:raise RuntimeError('安全设置检查失败')
    if proc.returncode:issues.append('settings')


def main():
    os.umask(0o077)
    os.chdir(DESKTOP)
    os.environ.update(CARGO_HOME=str(DESKTOP/'.build/cargo'), CARGO_NET_OFFLINE='true',
                      CARGO_TARGET_DIR=str(DESKTOP/'target'), PATH=str(NODE.parent)+':'+os.environ['PATH'],
                      CLANG_MODULE_CACHE_PATH=str(DESKTOP/'.build/clang'))
    base.run([*base.PY,'scripts/check-isolation.py'])
    issues=[]
    modes=sys.argv[1:] or ['quit','close']
    assert set(modes)<={'quit','close'}
    for action in modes:
        tests=Runs()
        try:
            before=metadata_digest()
            try:
                if action=='quit':model(tests,issues)
                windows(tests,action,issues)
                base.security(tests)
            finally:
                after=metadata_digest()
                state='未比较' if before is None or after is None else '一致' if before==after else '不一致'
                print('隔离-10',state,flush=True)
                if state=='不一致':raise RuntimeError('隔离-10 不一致')
        except BaseException:
            tests.retain_failure()
            raise
        if issues:tests.retain_failure()
        else:tests.clean_success()
    if issues:sys.exit('未通过 '+','.join(issues))
    print('补充验收通过',modes,flush=True)


if __name__=='__main__':
    main()
