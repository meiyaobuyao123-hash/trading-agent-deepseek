"""Apple signing is separate from the release-manifest signature.

Only the identity reference and the name of a notarytool profile are used.
An available identity but missing notary credentials is a hard release error.
"""
import json
import plistlib
import re
import subprocess
import tempfile
from pathlib import Path

SECURITY = '/usr/bin/security'
SIGN = '/usr/bin/codesign'
XCRUN = '/usr/bin/xcrun'
PROFILE = 'MoneyAgent-notary'
MAGIC = {bytes.fromhex(s) for s in ('cafebabe','bebafeca','feedface','cefaedfe','cffaedfe','feedfacf','cafebabf','bfbafeca')}

def call(argv, seconds=80):
    result = subprocess.run(list(map(str, argv)), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=seconds, check=False)
    if result.returncode:
        raise RuntimeError(f'Apple 发布步骤失败 {Path(argv[0]).name} {result.returncode}，请检查证书和本机公证配置')
    return result.stdout.decode('utf-8')

def select(run=call):
    output = run([SECURITY, 'find-identity', '-v', '-p', 'codesigning'])
    matches = re.findall(r'^\s*\d+\)\s+([A-Fa-f0-9]{40})\s+"Developer ID Application: [^"\n]+"', output, re.M)
    if not matches:
        if 'Developer ID Application:' in output:
            raise RuntimeError('无法安全识别开发者证书')
        return None
    if len(set(matches)) != 1:
        raise RuntimeError('存在多个开发者身份，请在本机核对发布身份')
    return matches[0]

def code_paths(app):
    contents = app/'Contents'
    main = contents/'MacOS'/plistlib.loads((contents/'Info.plist').read_bytes())['CFBundleExecutable']
    if not main.is_file() or main.is_symlink() or main.parent != contents/'MacOS':
        raise ValueError('主程序不可用')
    binaries, bundles = [], []
    for p in contents.rglob('*'):
        if p.is_symlink():
            if not p.resolve().is_relative_to(app.resolve()):
                raise ValueError('资源链接指向外部')
            continue
        if p == main:
            continue
        if p.is_dir() and p.suffix in {'.framework','.app','.appex','.xpc'}:
            bundles.append(p)
        elif p.is_file():
            with p.open('rb') as f:
                if f.read(4) in MAGIC:
                    binaries.append(p)
    order = lambda p: (-len(p.parts), str(p))
    return sorted(binaries, key=order) + sorted(bundles, key=order) + [app]

def entitlements(path):
    # The helpers, the main binary and native modules need no additional entitlements.
    # Only the pinned Node executable runs V8. No library-validation exception.
    if path.parts[-4:] == ('runtime','node','bin','node'):
        return {'com.apple.security.cs.allow-jit': True}
    return {}

class AppleRelease:
    def __init__(self, identity, run=call):
        self.identity, self.run = identity, run

    def sign(self, path):
        self.run([SIGN, '--force', '--timestamp', '--sign', self.identity, path])

    def sign_bundle(self, app):
        with tempfile.TemporaryDirectory() as work:
            rights = Path(work)/'rights.plist'
            for p in code_paths(app):
                args = [SIGN, '--force','--timestamp','--options','runtime','--sign',self.identity]
                grants = entitlements(p)
                if grants:
                    rights.write_bytes(plistlib.dumps(grants))
                    args.extend(['--entitlements',rights])
                self.run([*args,p])
                self.run([SIGN,'--verify','--strict',p])
        self.run([SIGN,'--verify','--strict','--deep',app])

    def notarize(self, file, target):
        out = self.run([XCRUN,'notarytool','submit',file,'--keychain-profile',PROFILE,
                        '--output-format','json','--wait','--timeout','8m'], 520)
        if json.loads(out).get('status') != 'Accepted':
            raise RuntimeError('公证没有通过，禁止发布')
        for op in ('staple','validate'):
            self.run([XCRUN,'stapler',op,target])
        app = target.suffix == '.app'
        args = ['--type','execute'] if app else ['--type','open','--context','context:primary-signature']
        self.run(['/usr/sbin/spctl','--assess',*args,target])

    def app(self, app):
        self.sign_bundle(app)
        with tempfile.TemporaryDirectory(dir=app.parent) as temp:
            archive = Path(temp)/'MoneyAgent.zip'
            self.run(['/usr/bin/ditto','-c','-k','--keepParent',app,archive],180)
            self.notarize(archive,app)

    def dmg(self, dmg):
        self.sign(dmg)
        self.notarize(dmg,dmg)
        self.run([SIGN,'--verify',dmg])
