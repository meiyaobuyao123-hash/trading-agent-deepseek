"""只生成本机体验服务的公钥配置。销售构建在配置完成前一律拒绝。"""
from pathlib import Path
import json, os, re, subprocess, sys
root=Path(__file__).resolve().parents[1]
config=json.loads((root/'src-tauri/tauri.conf.json').read_text())
identity=config['identifier']
if not identity.endswith('.licensetest') or '--sale' in sys.argv:
    sys.exit('体验专用配置，拒绝销售打包。')
personal='--personal' in sys.argv
if personal:
    if '--qa' in sys.argv or '--fixture' in sys.argv:sys.exit('个人包禁止模拟凭据')
    identity=identity.removesuffix('.licensetest')
base=Path(os.environ.get('MA_TEST_ROOT',Path.home()/'Library/Application Support/MoneyAgent-Local-V2'))
keys=json.loads((base/'testing-public.json').read_text())
if sorted(keys)!=['main','next','update'] or not all(re.fullmatch('[A-Za-z0-9_-]{43}',v) for v in keys.values()):sys.exit('测试公钥不完整')
out=root/'.build'
swift=out/'TestPins.swift'
swift.write_text('let publicKeys: [String:String] = [' + ','.join(json.dumps(k)+':'+json.dumps(v) for k,v in keys.items())+']\nlet testService='+json.dumps(identity+'.license-v2')+'\nlet clientVersion='+json.dumps(config['version'])+'\n')
fixture='--fixture' in sys.argv
subprocess.run(['xcrun','swiftc','-O','-parse-as-library','-module-cache-path',out/'clang',*(['-D','PERSONAL'] if personal else []),*(['-D','FIXTURE'] if fixture or '--qa' in sys.argv else []),root/'license/License.swift',swift,'-o',out/('test-lease' if fixture else 'resources/license-helper')],check=True)
