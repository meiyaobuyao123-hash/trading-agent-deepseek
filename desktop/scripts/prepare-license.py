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
swift.write_text('let publicKeys: [String:String] = [' + ','.join(json.dumps(k)+':'+json.dumps(v) for k,v in keys.items())+']\nlet testService='+json.dumps(identity+'.license-v2')+'\n')
fixture='--fixture' in sys.argv
import hashlib,shutil
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
dest=out/('test-lease' if fixture else 'resources/license-helper')
# 编译和复制先写到独立目录，避免覆盖只读助手或混用测试身份。
import tempfile
pending=tempfile.TemporaryDirectory(dir=out)
final_dest=dest
dest=Path(pending.name)/final_dest.name
# 正式授权助手与版本号解耦，首次封存必须显式执行。源码或签发身份改变需要重新评审。
pins=root/'license/helper-lock.json'
frozen=out/'pinned-helpers/license-helper'
freeze='--freeze' in sys.argv
if freeze and (not personal or pins.exists() or frozen.exists()):
    sys.exit('仅允许在尚未封存时初始化个人版授权助手')
identity_hash={'source':digest(root/'license/License.swift'),'pins':digest(swift)}
if personal and not freeze:
    lock=json.loads(pins.read_text())
    if frozen.is_symlink() or lock!={**identity_hash,'sha256':digest(frozen)}:
        sys.exit('授权助手与封存版本不一致，禁止构建。不得自动更换身份。')
    shutil.copy2(frozen,dest)
    # Tauri 需要覆盖自己管理的构建副本。只读封存原件始终不动。
    dest.chmod(0o700)
    if digest(dest)!=lock['sha256']:sys.exit('授权助手复制异常')
    os.replace(dest,final_dest)
    sys.exit(0)
subprocess.run(['xcrun','swiftc','-O','-parse-as-library','-module-cache-path',out/'clang',*(['-D','PERSONAL'] if personal else []),*(['-D','FIXTURE'] if fixture or '--qa' in sys.argv else []),root/'license/License.swift',swift,'-o',dest],check=True)
if freeze:
    frozen.parent.mkdir(exist_ok=True)
    shutil.copy2(dest,frozen)
    frozen.chmod(0o500)
    pins.write_text(json.dumps({**identity_hash,'sha256':digest(frozen)},indent=2)+'\n')
os.replace(dest,final_dest)
