"""Inspect the release package without launching its Tauri executable."""
import base64
import hashlib
import http.client
import json
import os
import plistlib
import signal
import socket
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from test_paths import DESKTOP, RELEASE, checked_run, NODE_SPEC, NODE, HARNESS_VERSION

suite = checked_run(os.environ['DSH_TEST_RUN'])
fixture = suite/'network-boundary'
data = fixture/'packaged'
runtime = RELEASE/'Contents/Resources/runtime'
bundle = runtime/'harness'
node = runtime/'node/bin/node'
entry = bundle/'desktop-entry.mjs'
binary = (RELEASE/'Contents/MacOS/deepseek-harness-desktop').read_bytes()
assert all(flag not in binary for flag in [b'--m1-test-data',b'--m1-test-broker'])
print('发行版二进制不含两项测试参数', flush=True)
spec = json.loads((DESKTOP/'src-tauri/tauri.conf.json').read_bytes())
# Debug Web Inspector support must not leak into the shipped macOS bundle.
features = subprocess.check_output([
    'cargo','tree','--offline','--locked','--manifest-path','src-tauri/Cargo.toml',
    '--target','aarch64-apple-darwin','--edges','normal','--prefix','none',
    '--format','{p}|{f}'], cwd=DESKTOP, text=True)
for crate in ('tauri','tauri-runtime','tauri-runtime-wry','wry'):
    rows = [line.partition('|')[2].split(',') for line in features.splitlines() if line.startswith(crate+' v')]
    assert rows and not any('devtools' in row for row in rows), crate+' release devtools'
assert not any(w.get('devtools') for w in spec['app']['windows'])
assert b'setInspectable:' not in binary and b'developerExtrasEnabled' not in binary, 'Web Inspector in release'
print('发行版 devtools 特性、配置及 Web Inspector 开关检查通过', flush=True)
info = plistlib.loads((RELEASE/'Contents/Info.plist').read_bytes())
assert info['CFBundleShortVersionString']==spec['version'] and info['CFBundleIdentifier']==spec['identifier']
assert (DESKTOP/'runtime/package-lock.json').read_bytes()==(bundle/'package-lock.json').read_bytes()
assert (DESKTOP/'runtime/desktop-entry.mjs').read_bytes()==entry.read_bytes()
assert (DESKTOP/'runtime/trading/trading.patch.yml').read_bytes()==(bundle/'trading/trading.patch.yml').read_bytes()
assert (DESKTOP/'runtime/package.json').read_bytes()==(bundle/'package.json').read_bytes()
assert hashlib.sha256(node.read_bytes()).digest()==hashlib.sha256(NODE.read_bytes()).digest()
def inventory(base):
    return {str(p.relative_to(base)): p.stat().st_size for p in base.rglob('*')
            if p.is_file() and not p.is_symlink() and p.name!='.DS_Store'}
# Tauri dereferences some links at packaging time. All ordinary staged files must remain.
staged = inventory(DESKTOP/'.build/resources/harness')
actual = inventory(bundle)
assert all(actual.get(k)==v for k,v in staged.items()),'缺少发行资源或大小不符'
print('发行包常规文件',len(actual),'构建清单',len(staged),flush=True)
packages = bundle/'node_modules/@deepseek-ai'
watch = ['dsh-computer-use','dsh-cua','dsh-cua-macos','dsh-client-remote-connection',
         'dsh-plugin-recommendations','dsh-creation-recommendations','dsh-mcp-manager',
         'dsh-terminal-panel','dsh-deepseek-chat-import','dsh-session-log-deepseek',
         'dsh-session-telemetry-otel','dsh-client-product-analytics','dsh-host-product-telemetry-otel']
for name in ['dsh',*watch]:
    assert json.loads((packages/name/'package.json').read_bytes())['version']==HARNESS_VERSION
assert (packages/'libreoffice-kit-darwin-arm64/program').is_dir()
assert (bundle/'node_modules/node-pty/prebuilds/darwin-arm64/pty.node').is_file()

# Do not inspect a log or dump request contents. Record module family flags only.
observation = data/'state/modules.json'
probe = r"""
import {registerHooks} from 'node:module';
import {writeFileSync} from 'node:fs';
const selected = new Set(SELECTED);
const seen = new Map(), parents = new Map();
function name(url) {
  if (!url?.startsWith('file:')) return 'entry';
  const path = new URL(url).pathname;
  const relative = path.split('/node_modules/').at(-1);
  return (relative===path ? path.split('/').at(-1) : relative.replace(/^@deepseek-ai\//,''))
    .replace(/[^a-zA-Z0-9_.@/-]/g,'_').slice(0,210);
}
registerHooks({
 resolve(specifier,context,next){
   const result=next(specifier,context);
   if (result.url.includes('/node_modules/@deepseek-ai/')&&!parents.has(result.url))
     parents.set(result.url,name(context.parentURL));
   return result;
 },
 load(url,context,next){
   const result=next(url,context);
   const key=url.split('/node_modules/@deepseek-ai/')[1]?.split('/')[0];
   if(selected.has(key)&&!seen.has(url)){
     seen.set(url,{key,file:name(url),source:parents.get(url)??'entry'});
     writeFileSync(process.env.DSH_TEST_MODULE_FLAGS,JSON.stringify([...seen.values()]),{mode:0o600});
   }
   return result;
 }
});
""".replace('SELECTED',json.dumps(watch+['dsh-app-boot','dsh']))
launch=uuid.uuid4().hex
descriptor=data/'runtime'/('launch-'+launch+'.json')
env={'PATH':str(node.parent)+':/usr/bin:/bin:/usr/sbin:/sbin','LANG':'en_US.UTF-8',
     'DSH_DESKTOP_DESCRIPTOR':str(descriptor),'DSH_DESKTOP_LAUNCH_ID':launch,
     'DSH_TEST_MODULE_FLAGS':str(observation)}
for k,v in dict(DSH_HOME='harness',DSH_AGENTS_HOME='agents',XDG_CONFIG_HOME='config',
                XDG_CACHE_HOME='cache',XDG_DATA_HOME='data',XDG_STATE_HOME='state',
                TMPDIR='tmp',COREPACK_HOME='cache/corepack',npm_config_cache='cache/npm').items():
    env[k] = str(data/v)
preload = 'data:text/javascript;base64,'+base64.b64encode(probe.encode()).decode()
def observed(record, negative=False):
    rows=json.loads(record.read_bytes())
    for item in rows:
        if item['key'] in watch:
            print('negative' if negative else 'unexpected',item['file'],'<-',item['source'],flush=True)
    return rows


def negative_control():
    # A separate, empty profile. Never enable the native UI to reproduce a group import.
    root=data/'tmp/disabled-group'
    root.mkdir(mode=0o700)
    raw=(bundle/'trading/trading.patch.yml').read_text()
    marker='- id: cua-runtime\n  disabled: true\n  group: false\n'
    assert raw.count(marker)==1 and '- id: ui-cua\n  disabled: true\n  config:\n    enabled: false\n' in raw
    import shutil
    shutil.copytree(bundle/'trading/brand', root/'brand')
    patch=root/'negative.yml'
    patch.write_text(raw.replace(marker,marker.removesuffix('  group: false\n')).replace('__MARKET_PLUGIN_URL__',(bundle/'trading/trading-tools.mjs').as_uri()))
    flags=root/'modules.json'
    e={'PATH':env['PATH'],'LANG':env['LANG'],'DSH_TEST_MODULE_FLAGS':str(flags)}
    for key in ('DSH_HOME','DSH_AGENTS_HOME','XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME',
                'XDG_STATE_HOME','TMPDIR','COREPACK_HOME','npm_config_cache'):
        path=root/key.lower()
        path.mkdir(mode=0o700)
        e[key]=str(path)
    (root/'workspace').mkdir(mode=0o700)
    script="""
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const r=createRequire(process.argv[1]);
const pkg=name=>import(pathToFileURL(r.resolve('@deepseek-ai/'+name)));
const {runProfile}=await pkg('dsh/profile-boot');
const {loadLayeredEnv}=await pkg('dsh-app-boot');
const app=await runProfile({environment:loadLayeredEnv('dsh'),profile:'web',
  patchFiles:[process.argv[2]],args:['--host','127.0.0.1','--port','0','--no-open']});
await app.ctx.get('loader')?.await();
await app.shutdown.shutdown(0);
"""
    process=subprocess.Popen(['/usr/bin/sandbox-exec','-f',str(fixture/'packaged.sb'),str(node),
           '--import',preload,'--input-type=module','-e',script,str(entry),str(patch)],
           env=e,cwd=root/'workspace',start_new_session=True,stdin=subprocess.DEVNULL,
           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        code=process.wait(timeout=90)
    finally:
        if process.poll() is None:
            os.killpg(process.pid,signal.SIGTERM)
            process.wait(timeout=20)
    rows=observed(flags,True)
    assert code==0, '反例启动或关闭失败'
    hits=[x for x in rows if x['key'] in watch]
    assert {x['file'] for x in hits}=={'dsh-cua/lib/runtime-group.js'},'反例导入范围不符'
    assert all(x['source']!='entry' for x in hits),'反例引入来源缺失'
    print('group negative control passed',flush=True)

child = subprocess.Popen(['/usr/bin/sandbox-exec','-f',str(fixture/'packaged.sb'),str(node),
                          '--import',preload,str(entry)],env=env,cwd=data/'workspace',
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         start_new_session=True)
port=None
try:
    for _ in range(360):
        assert child.poll() is None, '打包的独立 Harness 提前退出'
        if descriptor.exists(): break
        time.sleep(.25)
    assert descriptor.exists(),'就绪超时'
    d=json.loads(descriptor.read_bytes())
    assert d['pid']==child.pid and d['launchId']==launch and d['node']==str(node)
    assert d['workspace']==str(data/'workspace') and d['nodeVersion']=='v'+NODE_SPEC['version']
    url=urlsplit(d['launchUrl'])
    assert url.scheme=='http' and url.hostname=='127.0.0.1' and url.port==d['port'] and url.port not in (0,3080,3090)
    port=url.port
    def fetch(path,headers):
        conn=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
        try:
            conn.request('GET',path,headers=headers)
            reply=conn.getresponse()
            return reply.status,reply.getheader('Set-Cookie'),reply.read()
        finally:
            conn.close()
    code,auth,_=fetch('/?'+url.query,{})
    assert code in (302,303) and auth
    status,_,body=fetch('/',{'Cookie':auth.split(';',1)[0]})
    assert status==200 and b'DeepSeek Harness' in body
    print('发行包 Node + Harness HTTP 200，工作区隔离',flush=True)
    time.sleep(2)
    seen={item['key'] for item in observed(observation)}
    assert {'dsh-app-boot','dsh'}<=seen, '未观察到必需模块'
    for name in watch:
        print(name,'loaded' if name in seen else 'not loaded',flush=True)
    assert not seen.intersection(watch),'有可选组件被加载'
finally:
    if child.poll() is None:
        os.killpg(child.pid,signal.SIGTERM)
    status=child.wait(timeout=20)
    assert status in (0,-signal.SIGTERM), 'Harness 退出异常'
    if port:
        with socket.socket() as s:
            assert s.connect_ex(('127.0.0.1',port))!=0
    print('本次独立进程已退出，端口已释放',flush=True)

def credential_failures():
    for case, content, mode in [('bad-document', b'bad: [', 0o600),
                                ('bad-mode', b'version: 1\n', 0o644)]:
        work=data/'tmp'/case
        work.mkdir(mode=0o700)
        e={'PATH':env['PATH'], 'LANG':env['LANG'], 'DSH_DESKTOP_LAUNCH_ID':uuid.uuid4().hex}
        for k in ('DSH_HOME','DSH_AGENTS_HOME','XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME',
                  'XDG_STATE_HOME','TMPDIR','COREPACK_HOME','npm_config_cache'):
            p=work/Path(env[k]).name
            p.mkdir(mode=0o700,exist_ok=True)
            e[k]=str(p)
        (work/'workspace').mkdir(mode=0o700)
        desc=work/'launch.json'
        e['DSH_DESKTOP_DESCRIPTOR']=str(desc)
        target=Path(e['DSH_HOME'])/'.credentials.yaml'
        with target.open('xb') as synthetic:
            synthetic.write(content)
        target.chmod(mode)
        original=target.stat()
        run=subprocess.run(['/usr/bin/sandbox-exec','-f',str(fixture/'packaged.sb'),node,entry],
            cwd=work/'workspace', env=e, timeout=45, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        assert run.returncode==78 and not desc.exists(),(case,run.returncode)
        assert target.stat().st_mtime_ns==original.st_mtime_ns and target.stat().st_mode==original.st_mode
        assert target.read_bytes()==content
        print('synthetic credentials rejected without mutation',case,flush=True)

negative_control()
credential_failures()
