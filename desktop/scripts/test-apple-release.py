"""Offline Apple flow. No real identity, network, App data or profile."""
from pathlib import Path
import subprocess as sp
import plistlib
import tempfile
import unittest

from apple_release import SIGN, AppleRelease, select, code_paths, entitlements

class ReleaseTests(unittest.TestCase):
    def test_no_certificate(self):
        self.assertIsNone(select(lambda _: '0 valid identities found'))
        with self.assertRaises(RuntimeError):
            select(lambda _: '1) unexpected "Developer ID Application: X"')

    def test_signing_protocol(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            # Synthetic leaf certificate only. Never save or import a signing key.
            cert=d/'fixture.cer'
            sp.run(['openssl','req','-newkey','rsa:2048','-x509','-nodes','-days','1',
                    '-subj','/CN=Developer ID Application: Offline Fixture',
                    '-keyout','/dev/null','-out',cert],check=True,stderr=sp.DEVNULL)
            fingerprint=sp.check_output(['openssl','x509','-in',cert,'-noout','-fingerprint','-sha1'],text=True)
            ref=fingerprint.strip().split('=')[-1].replace(':','')
            identity=select(lambda _: f' 1) {ref} "Developer ID Application: Offline Fixture"')
            self.assertEqual(identity,ref)
            app=d/'Fixture.app'
            pkg=app/'Contents'
            runtime=pkg/'Resources/runtime'
            (pkg/'MacOS').mkdir(parents=True)
            (runtime/'node/bin').mkdir(parents=True)
            (pkg/'Info.plist').write_bytes(plistlib.dumps(dict(
                CFBundleIdentifier='invalid.moneyagent.fixture',CFBundlePackageType='APPL',
                CFBundleExecutable='Test',CFBundleVersion='1')))
            c=d/'stub.c'
            c.write_text('int main(void){return 0;}')
            for p in (pkg/'MacOS/Test',runtime/'node/bin/node',runtime/'renew-helper'):
                sp.run(['xcrun','clang',c,'-o',p],check=True)
            paths=code_paths(app)
            self.assertEqual(paths,[runtime/'node/bin/node',runtime/'renew-helper',app])
            signed=[]
            stages=[]
            def simulate(cmd,timeout=80):
                if cmd[0]==SIGN:
                    if '--sign' in cmd:
                        self.assertEqual(cmd[cmd.index('--sign')+1],ref)
                        self.assertIn('--timestamp',cmd)
                        if cmd[-1].suffix!='.dmg':
                            self.assertIn('runtime',cmd)
                            signed.append(cmd[-1])
                            grants=plistlib.loads(cmd[cmd.index('--entitlements')+1].read_bytes()) if '--entitlements' in cmd else {}
                            self.assertEqual(grants,entitlements(cmd[-1]))
                            self.assertEqual(bool(grants),cmd[-1].name=='node')
                            # Use the real hardened-runtime tool with an ad hoc identity.
                            sp.run([('-' if v==ref else v) for v in cmd if v!='--timestamp'],check=True,stderr=sp.PIPE)
                    elif cmd[-1].suffix!='.dmg':
                        sp.run(cmd,check=True,stderr=sp.PIPE)
                elif cmd[1]=='notarytool':
                    self.assertIn('--keychain-profile',cmd)
                    stages.append('submit')
                    return '{"status":"Accepted"}'
                elif cmd[1]=='stapler':
                    stages.append(cmd[2])
                elif cmd[0]=='/usr/sbin/spctl':
                    stages.append('assess')
                elif cmd[0]=='/usr/bin/ditto':
                    sp.run(cmd,check=True)
                else:
                    self.fail('unexpected action')
                return ''
            process=AppleRelease(identity,simulate)
            process.app(app)
            process.dmg(d/'simulated.dmg')
            self.assertEqual(signed,paths)
            self.assertEqual(stages,['submit','staple','validate','assess']*2)

    def test_rejected(self):
        for state in ['Invalid','In Progress','Rejected']:
            def reject(cmd,timeout):
                self.assertEqual(cmd[1],'notarytool')
                return '{"status":"'+state+'"}'
            with self.assertRaises(RuntimeError):
                AppleRelease('simulation',reject).notarize(Path('a.zip'),Path('a.app'))
if __name__=='__main__':
    unittest.main()
