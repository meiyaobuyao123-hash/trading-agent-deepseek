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
from test_paths import DESKTOP, RELEASE, checked_run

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
info = plistlib.loads((RELEASE/'Contents/Info.plist').read_bytes())
assert info['CFBundleShortVersionString']==spec['version'] and info['CFBundleIdentifier']==spec['identifier']
assert (DESKTOP/'runtime/package-lock.json').read_bytes()==(bundle/'package-lock.json').read_bytes()
assert (DESKTOP/'runtime/desktop-entry.mjs').read_bytes()==entry.read_bytes()
assert (DESKTOP/'runtime/package.json').read_bytes()==(bundle/'package.json').read_bytes()
node_spec = json.loads((DESKTOP/'runtime/node-version.json').read_bytes())
assert node_spec['version']=='24.12.0'
assert hashlib.sha256(node.read_bytes()).digest()==hashlib.sha256((DESKTOP/'.build/node-v24.12.0-darwin-arm64/bin/node').read_bytes()).digest()
def inventory(base):
    return {str(p.relative_to(base)): p.stat().st_size for p in base.rglob('*')
            if p.is_file() and not p.is_symlink() and p.name!='.DS_Store'}
# Tauri dereferences some links at packaging time. All ordinary staged files must remain.
staged = inventory(DESKTOP/'.build/resources/harness')
actual = inventory(bundle)
assert all(actual.get(k)==v for k,v in staged.items()),'缺少发行资源或大小不符'
print('发行包常规文件',len(actual),'构建清单',len(staged),flush=True)
packages = bundle/'node_modules/@deepseek-ai'
watch = ['dsh-computer-use','dsh-cua','dsh-cua-bundle','dsh-experimental-cua-macos',
         'dsh-terminal-panel','dsh-deepseek-chat-import']
for name in ['dsh',*watch]:
    assert json.loads((packages/name/'package.json').read_bytes())['version']=='0.2.2-rc.5'
assert (packages/'libreoffice-kit-wasm/assets/dsoffice.wasm').is_file()
assert (bundle/'node_modules/node-pty/prebuilds/darwin-arm64/pty.node').is_file()

# Do not inspect a log or dump request contents. Record module family flags only.
observation = data/'state/modules.json'
probe = r"""
import {registerHooks} from 'node:module';
import {writeFileSync} from 'node:fs';
const selected = new Set(SELECTED);
const seen = new Set();
registerHooks({load(url,context,next){
 const result=next(url,context);
 const key=url.split('/node_modules/@deepseek-ai/')[1]?.split('/')[0];
 if(selected.has(key)&&!seen.has(key)){
   seen.add(key);
   writeFileSync(process.env.DSH_TEST_MODULE_FLAGS,JSON.stringify([...seen]),{mode:0o600});
 }
 return result;
}});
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
    assert d['workspace']==str(data/'workspace') and d['nodeVersion']=='v24.12.0'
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
    seen=set(json.loads(observation.read_bytes()))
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
