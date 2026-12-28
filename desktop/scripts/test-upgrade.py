"""Supplementary 1.5 tests. Only fresh paths, never the real GUI or user profiles."""
import importlib
import json
import os
from pathlib import Path
import re
import signal
import plistlib
import uuid
import shutil
import socket
import subprocess as sp
import sys
import time

from test_paths import (Runs, BROKER, DESKTOP, NODE, RELEASE, TEST_ID, checked_run,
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


def brand_keychain(runs):
    """Compile one isolated probe, then use it from both app names. No Broker access."""
    root=checked_run(runs.data)
    assert receipt(root)==runs.marker
    names=['DeepSeek Trading Agent Test', 'MoneyAgent Test']
    plist=root/'probe.plist'
    plist.write_bytes(plistlib.dumps({'CFBundleIdentifier':TEST_ID,'CFBundleName':names[0]}))
    compiled=root/'brand-selftest'
    base.run(['/usr/bin/xcrun','swiftc','-O','-module-cache-path',DESKTOP/'.build/clang',
              DESKTOP/'scripts/brand-keychain.swift','-o',compiled,
              '-Xlinker','-sectcreate','-Xlinker','__TEXT','-Xlinker','__info_plist','-Xlinker',plist])
    binaries=[]
    for index,name in enumerate(names):
        binary=root/(name+'.app')/'Contents/MacOS/brand-selftest'
        binary.parent.mkdir(mode=0o700,parents=True)
        (binary.parent.parent/'Info.plist').write_bytes(plistlib.dumps({
            'CFBundleIdentifier':TEST_ID,'CFBundleName':name,'CFBundleExecutable':binary.name,
            'CFBundlePackageType':'APPL','CFBundleVersion':str(index+1)}))
        shutil.copy2(compiled,binary)
        assert binary.resolve()==binary and os.access(binary,os.X_OK)
        binaries.append(binary)
    assert binaries[0].read_bytes()==binaries[1].read_bytes()==compiled.read_bytes()
    print('合成探针只编译一次，两份可执行文件逐字节一致',flush=True)
    account=str(uuid.uuid4())
    def act(which,op):
        try:
            result=sp.run([binaries[which],op],cwd=root,input=account+'\n',capture_output=True,
                          text=True,timeout=15,env={'PATH':'/usr/bin:/bin','TMPDIR':str(root)})
        except sp.TimeoutExpired:
            if op!='verify':
                raise
            print('合成钥匙串跨名称读取超时，未通过',flush=True)
            return False
        if not re.fullmatch(r'-?\d+',result.stdout.strip()):
            raise RuntimeError(f'合成探针 {op} 未返回状态，进程退出码 {result.returncode}')
        print('独立探针',names[which],op,int(result.stdout),flush=True)
        return result.returncode==0 and int(result.stdout)==0
    if not act(0,'create'):
        raise RuntimeError('未创建专用测试项')
    try:
        if not act(1,'verify'):
            raise RuntimeError('品牌-10 跨名称读取失败，停止')
    finally:
        if not act(0,'cleanup'):
            raise RuntimeError('未能清理本次合成项')


def model(runs, issues):
    base.run([*base.CARGO, 'trading::profile_tests::export_network_profile',
              '--', '--ignored', '--test-threads=1'], DSH_TEST_UPGRADE='1')
    boundary = checked_run(runs.data)/'network-boundary'
    base.run([NODE,DESKTOP/'scripts/brand-storage.mjs'],cwd=runs.data)
    for migration in ('roundtrip','roundtrip22','prior','v041'):
        check_model(boundary,migration,issues)


def check_model(boundary,migration,issues):
    reference=migration=='roundtrip22'
    old=DESKTOP/'dist/0.2.2-task15/DeepSeek Trading Agent.app' if reference else previous
    from deployment import backup, restore, inventory
    prior=migration in ('prior','v041')
    baseline=json.loads((DESKTOP/'scripts/previous-release.json').read_bytes())
    if migration=='v041':baseline={'version':'0.4.1','tools':["ask_user_question","cn_candles","cn_dragon_tiger","cn_fundamentals","cn_limit_up","cn_news","cn_quote","cn_screen","cn_search","market_candles","market_funding_history","market_orderbook","market_overview","web_fetch","web_search"]}
    if prior:old=DESKTOP/'dist'/baseline['version']/'MoneyAgent.app'
    for phase in (('fresh',) if migration=='probe' else ('seed','upgrade','rollback') if prior else ('seed','upgrade') if reference else ('fresh','seed','upgrade','rollback')):
        new = phase in ('fresh','upgrade')
        app = RELEASE if new else old
        runtime = app/'Contents/Resources/runtime'
        node = runtime/'node/bin/node'
        entry = runtime/'harness/desktop-entry.mjs'
        spec = 'packaged.sb' if new else migration+'.sb' if prior else ('reference.sb' if reference else 'previous.sb')
        sample = boundary/'packaged/tmp'/('fresh' if phase=='fresh' else migration)
        if phase in ('seed','fresh'):
            sample.mkdir(mode=0o700)
            (sample/'workspace').mkdir(mode=0o700)
        if phase=='upgrade':
            saved=backup(sample)
            snapshot=inventory(saved)
        if phase=='rollback':
            assert inventory(saved)==snapshot
            kept=restore(sample,saved)
            assert inventory(sample)==snapshot and (kept/'state/upgrade.json').exists()
            assert not (sample/'state/upgrade.json').exists()
            assert inventory(saved)==snapshot
        directory(sample)
        e = {'PATH':str(node.parent)+':/usr/bin:/bin','LANG':'en_US.UTF-8'}
        for key, path in dict(DSH_HOME='harness', DSH_AGENTS_HOME='agents', XDG_CONFIG_HOME='config',
                       XDG_CACHE_HOME='cache',XDG_DATA_HOME='data',XDG_STATE_HOME='state',
                       TMPDIR='tmp',COREPACK_HOME='cache/corepack',npm_config_cache='cache/npm').items():
            (sample/path).mkdir(mode=0o700,parents=True,exist_ok=True)
            e[key] = str(sample/path)
        if prior:e['TEST_PRIOR_TOOLS']=','.join(baseline['tools'])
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
        print('checks',migration,phase,info.get('routes'),info.get('sidebar'),info.get('shadowed'),info.get('maintenance'),info.get('errorSite'),info.get('fail'),info.get('egress'),flush=True)
        if 'fingerprint' in info:
            print('request',migration,phase,info['fingerprint'],flush=True)
        if migration=='prior':
            if phase=='seed': original=info.get('fingerprint')
            elif original is None or not info.get('fingerprint'): issues.append(phase+'-request-missing')
            elif phase=='upgrade':
                # V1.2 changes nine market tools, four security descriptions and two source fields.
                for key in ('system','common'):
                    if original[key]!=info['fingerprint'][key]:issues.append(phase+'-'+key+'-changed')
                if original['tools']==info['fingerprint']['tools']:issues.append('unchanged-tools')
            elif original!=info.get('fingerprint'): issues.append(phase+'-request-changed')
        if new and any('session-search' in f.parts and f.is_file() for f in sample.rglob('*')):
            raise RuntimeError('搜索索引落盘')
        if phase=='fresh' and info.get('contract'):
            print('Tool lengths',info['contract'],flush=True)
        if prior and not new:assert sorted(info['tools'])==baseline['tools'] and not info['uploads']
        if not new and not reference and not prior:info.pop('tools',None)
        print(phase,rc,json.dumps(info,ensure_ascii=False)[:600],flush=True)
        if info['egress'] or info['active'] or ((new or reference) and info['uploads']) or (sample/'state/mcp-started').exists():
            raise RuntimeError('安全检查失败 '+phase)
        if (new or reference) and (set(info['tools'])-(set(["account_overview","ask_user_question","cn_candles","cn_dragon_tiger","cn_fundamentals","cn_limit_up","cn_news","cn_quote","cn_screen","cn_search","draft_alert","draft_dca","draft_discard","draft_grid","draft_order","draft_recurring","draft_rule","draft_update","ht_cohort_history","ht_cohort_now","ht_coin_positions","ht_wallet","journal_add","journal_close","journal_list","market_candles","market_funding_history","market_options","market_orderbook","market_overview","market_positioning","market_rank","market_search","market_session","sec_candles","sec_market","sec_quote","sec_search","strategy_change","strategy_pause","strategy_status","strategy_stop","web_fetch","web_search"]) if new else {'ask_user_question','web_search','web_fetch'})):
            raise RuntimeError('模型出现额外工具')
        if rc or info['stage']!='complete' or info['fail']:
            issues.append(phase+'-'+info['stage'])


def alive(pid):
    try:os.kill(pid,0)
    except ProcessLookupError:return False
    return True


def windows(runs, action, issues, *, brand=None):
    app = checked_run(runs.app,fresh=True)
    env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LANG':'en_US.UTF-8',
         'TMPDIR':str(runs.data),'DSH_TEST_OWNER':runs.marker,'DSH_TEST_ACTION':action}
    binary=test_app() if brand is None else brand.executable()
    if brand and brand.mode=='--mac':env['DSH_TEST_BRAND']='--brand'
    process=sp.Popen([binary,'--m1-test-data='+str(app),'--m1-test-broker='+str(BROKER)],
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
        if len(files)!=1:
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
        if not (app/'runtime/switched').is_file():
            issues.append(action+'-switch')
            print('未收到激活、隐藏、恢复的完成信号',process.poll(),len(files),flush=True)
            return
        if action=='close':
            if brand and brand.mode=='--mac':
                brand.native(runs,issues)
            else:
                check_settings(runs,files[0],issues,brand)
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

def check_settings(runs, descriptor, issues, brand=None):
    data=checked_run(runs.data)
    env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LANG':'en_US.UTF-8','TMPDIR':str(data)}
    proc=sp.run([NODE,DESKTOP/'scripts/check-settings.mjs',descriptor,data,*(['--brand' if brand.mode=='--web' else '--baseline'] if brand else [])],cwd=data,env=env,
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
                # Only after the GUI has exited, with both test roots owned and verified.
                if action=='close' and not issues:
                    assert receipt(checked_run(tests.app))==tests.marker
                    brand_keychain(tests)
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
