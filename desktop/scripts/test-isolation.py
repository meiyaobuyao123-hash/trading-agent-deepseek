#!/usr/bin/env python3
"""Run sequentially. No configured app, account services, or model requests."""
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import uuid
from test_paths import (DESKTOP, BROKER, CORE, RELEASE, Runs, TEST_ID, fresh_path,
                        test_app, metadata_digest, directory)

if not __debug__:
    sys.exit('禁止关闭断言')
from test_paths import NODE
CARGO = ['cargo','test','--manifest-path','src-tauri/Cargo.toml','--locked']
PY = [sys.executable,'-B']
STEP = '初始化'


def report(text):
    global STEP
    print(text, flush=True)
    STEP = text


def run(argv, cwd=DESKTOP, **extra):
    # Capture only test-runner output. Do not export the calling shell's secrets.
    allowed = ['PATH','HOME','TMPDIR','RUSTUP_HOME','RUSTUP_TOOLCHAIN','LANG','DSH_TEST_RUN',
               'DSH_TEST_APP_RUN','DSH_TEST_OWNER','DSH_UI_SEPARATE_TARGET','CARGO_HOME','CARGO_NET_OFFLINE',
               'CARGO_TARGET_DIR','CLANG_MODULE_CACHE_PATH','DEVELOPER_DIR','SDKROOT']
    env={key:os.environ[key] for key in allowed if key in os.environ}
    proc=sp.run(argv,cwd=cwd,env={**env,**extra},stdin=sp.DEVNULL,
                stdout=sp.PIPE,stderr=sp.STDOUT,text=True,errors='replace')
    clean = re.sub(r'\x1b\[[0-9;]*m','',proc.stdout)
    clean = re.sub(r'(?i)https?://\S+|0x[0-9a-f]{40,}|sk-[\w-]{12,}', '[redacted]',clean)
    for line in clean.splitlines():
        if re.search('cookie|token|authorization|session id|password|secret|passphrase|credential|launchurl|authurl',line,re.I):
            continue
        if proc.returncode and not re.search('connections.json|0x[0-9A-Fa-f]{12,}|[?&].*=',line) or re.search(r'test result:|^test .+ \.\.\. (ok|ignored)|\bpassed\b|primary contrast invalid |keyboard probe|draft measurements|passing|appExited|denied|隔离|^发行|^本次|^packaged|loaded$|isolated native review|^negative |^unexpected ',line):
            print(line[:520] if re.search(r'viewport passed|VIEWPORT_MISMATCH|HEADER_MISMATCH',line) else line[:280],flush=True)
    if proc.returncode:
        raise RuntimeError('命令退出码 '+str(proc.returncode))
    return proc.stdout if "scripts/test-network.mjs" in argv else clean


def reject_invalid(runs):
    exe=test_app()
    target='--m1-test-data='+str(runs.app)
    fixture='--m1-test-broker='+str(BROKER)
    link=fresh_path()
    link.symlink_to(runs.data, target_is_directory=True)
    try:
        for label,args in [
                ('无参数',[]),('缺路径',[fixture]),('缺 Broker',[target]),
                ('已有目录',['--m1-test-data='+str(runs.data),fixture]),
                ('链接',['--m1-test-data='+str(link),fixture]),
                ('根外',['--m1-test-data='+str(DESKTOP/runs.app.name),fixture]),
                ('路径穿越',['--m1-test-data='+str(runs.data/'..'/runs.app.name),fixture]),
                ('非合成 Broker',[target,'--m1-test-broker='+str(DESKTOP/'other.mjs')]),
                ('重复参数',[target,target,fixture])]:
            p=sp.run([str(exe),*args],cwd=runs.data,env={'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8'},
                     stdin=sp.DEVNULL,capture_output=True,timeout=12)
            assert p.returncode==64 and '拒绝启动测试版'.encode() in p.stderr, label
            assert not os.path.lexists(runs.app)
            print('正确拒绝', label,flush=True)
    finally:
        if link.is_symlink() and os.readlink(link)==str(runs.data):
            link.unlink()
    p=sp.run([*PY,'scripts/verify-runtime.py','start','--bundle',TEST_ID.removesuffix('.test')],
             cwd=DESKTOP,capture_output=True)
    assert p.returncode!=0 and '只接受指定独立测试标识'.encode() in p.stderr
    print('verify-runtime 拒绝正式标识',flush=True)


def keychain(runs):
    # Independent random account. SecItemAdd must succeed before any read or delete.
    probe = runs.data/'probe'
    swift = runs.data/'probe.swift'
    source=(CORE/'packages/core/test/keychain-probe.swift').read_text()
    old = 'com.wenruiwei.tradingagent.claude.trading.selftest'
    assert source.count(old)==1
    swift.write_text(source.replace(old,TEST_ID+'.selftest'))
    run(['/usr/bin/xcrun','swiftc','-module-cache-path',DESKTOP/'.build/clang',swift,'-o',probe])
    account = 'm1-'+str(uuid.uuid4())
    def act(op):
        return json.loads(sp.check_output([probe,op,account],cwd=runs.data))['ok']
    if not act('create'):
        raise RuntimeError('合成项创建失败')
    try:
        assert act('read')
        run([*CARGO,'harness_keychain_isolation','--','--ignored','--test-threads=1'],
            M1_KEYCHAIN_PROBE=str(probe),M1_KEYCHAIN_ACCOUNT=account)
    finally:
        if not act('delete'):
            raise RuntimeError('合成项清理失败')
        print('仅本次合成项已清理',flush=True)


def security(runs):
    def scan():
        p=sp.run([NODE,'scripts/security.mjs','--deepseek-only'],cwd=CORE,
                 env={k:os.environ[k] for k in ['PATH','HOME','DSH_TEST_RUN','DSH_TEST_APP_RUN','DSH_TEST_OWNER']},
                 stdin=sp.DEVNULL,capture_output=True,text=True)
        if p.returncode not in (0,1) or not p.stdout.strip():
            reasons=re.findall(r'(?:Error|Exception): ([^\n]{1,100})',p.stderr)
            raise RuntimeError('安全扫描未完成 '+str([x for x in reasons if x.startswith(('拒绝测试','不是本轮'))]))
        return p.returncode,json.loads(p.stdout)
    probes=[]
    try:
        for i,root in enumerate([runs.data,runs.app]):
            for file in ['sessions/example.jsonl','logs/example.log','runtime/example.json','connections.json']:
                p=root/'scan-negative'/file
                p.parent.mkdir(parents=True,exist_ok=True)
                with p.open('x') as f:
                    probes.append((p,TEST_ID+':testdata:'+str(i)+':scan-negative/'+file))
                    json.dump({'apiKey':'sk-'+uuid.uuid4().hex},f)
        code,result=scan()
        assert code==1 and not result['passed']
        paths={f['path'] for f in result['findings'] if f['rule']=='key-prefix'}
        assert all(label in paths for _,label in probes),'安全扫描漏报合成密钥'
        print('两目录合成密钥反例拒绝',len(probes),flush=True)
    finally:
        for p,_ in probes:
            p.unlink()
    code,result=scan()
    if code or not result['passed'] or result['findings']:
        for f in result['findings'][:12]:
            label=re.sub(r'[^\w./:-]','_',f['path'])
            print('安全扫描命中',f['rule'],label[:180],flush=True)
        raise RuntimeError('安全扫描发现残留')
    assert len(result['filesScanned'])==2 and min(result['filesScanned'])>0
    print('安全扫描通过',result['filesScanned'],'历史',result['historyBlobs'],'登录网址文件',result['knownPrivateHarnessRuntimeAuthRecords'],flush=True)


def window_regression(runs):
    try:
        run([NODE,'scripts/test-web-regression.mjs'], DSH_UI_REVIEW='1' if os.environ.get('DSH_UI_REVIEW')=='1' else '0')
    except RuntimeError:
        # Only a deferred, ordinary UI failure may continue to the independent scan.
        # An isolation or geometry failure must stop after the process check.
        if ((runs.data/'wdio/test-artifacts/ordinary-ui-failure').is_file()
                and (runs.data/'wdio/cleanup.json').is_file()):
            security(runs)
            export_ui(runs,partial=True)
        raise


def checks(runs):
    report('静态正式标识检查及负例')
    run([*PY,'scripts/check-isolation.py'])
    report('产品补丁合并与未知组件负例')
    run([*PY,'scripts/check-trading-profile.py'])
    report('测试版参数和路径负例')
    reject_invalid(runs)
    report('Rust 常规测试')
    run([*CARGO,'--','--test-threads=1'])
    report('模拟家目录金丝雀、依赖隐藏、包内 PTY 和导出 profile')
    run([*CARGO,'trading::profile_tests','--','--ignored','--test-threads=1'])
    report('合成钥匙串隔离')
    keychain(runs)
    report('DeepSeek 网络探针')
    out=json.loads(run([NODE,'scripts/test-network.mjs','--deepseek-only']))
    for item in out['cases']:
        assert item['pass']
        print(item['test'],'passed',item.get('attempts',''),flush=True)
    report('trading-core 单元测试')
    result=run([NODE,'node_modules/vitest/vitest.mjs','run','--no-file-parallelism'],cwd=CORE)
    assert int(re.search(r'Tests\s+(\d+) passed',result)[1])>=116,'核心测试数量不完整（包括原有 33 项）'
    report('显示格式单元测试')
    formats=run([NODE,'node_modules/vitest/vitest.mjs','run','--root','packages/ui','--no-file-parallelism'],cwd=CORE)
    assert int(re.search(r'Tests\s+(\d+) passed',formats)[1])>=9,'显示格式单元测试不完整'
    report('发行资源、无测试参数、独立 Harness、可选模块')
    run([*PY,'scripts/check-packaged-runtime.py'])
    report('合成 Broker 设置重启')
    run([NODE,'scripts/release-broker-deepseek.mjs'],cwd=CORE)
    report('M1 串行界面和退出回收')
    window_regression(runs)
    assert json.loads((runs.data/'wdio/cleanup.json').read_bytes())==dict(
        appExited=True,harnessExited=True,brokerExited=True,portReleased=True,noKey=True)
    report('两个隔离目录安全扫描及反例')
    security(runs)
    export_ui(runs)
    print('独立测试目录和权限检查完成', flush=True)


def export_ui(runs,partial=False):
    if os.environ.get('DSH_UI_REVIEW')=='1':
        import shutil
        from test_paths import checked_run, receipt
        assert receipt(checked_run(runs.data)) == runs.marker
        src=runs.data/'wdio/test-artifacts/screenshots'
        dest=DESKTOP/'.build'/('ui-review-'+runs.data.name)
        expected={f'{stem}-{size}.png' for stem in ['startup','failure','settings','empty-exchanges','empty-assets',
                  'connect-1','connect-2','connect-2-hl','connect-3','connect-4','disconnect','assets','exchanges','agent']
                  for size in ['960x640','1440x820']}
        actual={p.name for p in src.glob('*.png')}
        if partial:
            dest=dest.with_name(dest.name+'-incomplete')
            assert actual<=expected
        else:
            assert actual==expected
        dest.mkdir(mode=0o700)
        for name in sorted(actual):
            p=src/name
            assert p.resolve()==p and p.is_file() and p.stat().st_size<5000000
            shutil.copyfile(p,dest/name)
        assert receipt(checked_run(runs.app)) == runs.marker
        for name in ['draft-A.png','draft-B.png','draft-C.png','draft-rect.json','keyboard.json']:
            p=runs.app/'runtime'/name
            if partial and not p.exists():
                continue
            assert p.resolve()==p and p.is_file() and p.stat().st_size<5000000
            (dest/'proof').mkdir(exist_ok=True)
            shutil.copyfile(p,dest/'proof'/name)
        if not partial:
            strategy=src.parent/'strategy'
            manifest=strategy/'screens.json'
            assert manifest.resolve()==manifest and manifest.is_file()
            screens=json.loads(manifest.read_bytes())
            assert sum(int(name[:2])<27 for name in screens)==62
            assert {name for name in screens if int(name[:2])>=27}=={
                f'{scene}-{width}' for width in [960,1440] for scene in [
                    '27-existing','27-equity','27-normal','27-partial','27-failed','27-loading',
                    '28-base','28-alert','29-filter']}
            assert len(screens)==80
            (dest/'strategy').mkdir(mode=0o700)
            for stem in screens:
                assert re.fullmatch(r'[\w-]+-(960|1440)',stem)
                p=strategy/(stem+'.png')
                assert p.resolve()==p and p.is_file() and p.stat().st_size<5000000
                shutil.copyfile(p,dest/'strategy'/p.name)
            shutil.copyfile(manifest,dest/'strategy'/manifest.name)
        print('仅导出本轮合成截图',dest.name,len(actual),flush=True)


def main():
    os.umask(0o077)
    os.chdir(DESKTOP)
    os.environ.update(CARGO_HOME=str(DESKTOP/'.build/cargo'), CARGO_NET_OFFLINE='true',
                      CARGO_TARGET_DIR=str(DESKTOP/'target'), PATH=str(NODE.parent)+':'+os.environ['PATH'],
                      CLANG_MODULE_CACHE_PATH=str(DESKTOP/'.build/clang'))
    print('请退出 0.2.0 并保持关闭，运行中时隔离-10 未比较。',flush=True)
    runs=None
    before=metadata_digest()
    try:
        try:
            runs=Runs()
            checks(runs)
        finally:
            after=metadata_digest()
            verdict='未比较' if before is None or after is None else '一致' if before==after else '不一致'
            print('隔离-10',verdict,flush=True)
            if verdict=='不一致':
                raise RuntimeError('隔离-10 不一致，暂停并询问用户')
    except BaseException:
        if runs:
            runs.retain_failure()
        raise
    runs.clean_success()
    print('任务 1 隔离验收通过，本次测试目录已清理',flush=True)

if __name__=='__main__':
    try:
        main()
    except (AssertionError,RuntimeError,OSError,ValueError,sp.SubprocessError) as err:
        print('停止验收',STEP,type(err).__name__,str(err)[:120] if isinstance(err,(AssertionError,RuntimeError)) else '',flush=True)
        sys.exit(1)
