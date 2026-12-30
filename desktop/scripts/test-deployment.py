"""Exercise the real deployment operations only on synthetic data and test bundles."""
import contextlib
import io
from pathlib import Path
import plistlib
import stat
import tempfile
import unittest
from unittest.mock import patch
import deployment as d

def fake_app(folder, version):
    (folder/'Contents').mkdir(parents=True)
    (folder/'Contents/Info.plist').write_bytes(plistlib.dumps(dict(
        CFBundleName='MoneyAgent', CFBundleIdentifier=d.IDENT, CFBundleShortVersionString=version)))


class Deploy(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='deployment-',dir=d.ROOT/'.build')
        self.addCleanup(temp.cleanup)
        self.base=base=Path(temp.name).resolve()
        self.data=base/'data'
        self.old=base/'MoneyAgent.app'
        self.new=base/'dist/MoneyAgent.app'
        replacements=patch.multiple(d, DATA=self.data, APP=self.old, quit_app=lambda:None)
        replacements.start()
        self.addCleanup(replacements.stop)
        fake_app(self.new,d.VERSION)
        for name in ('harness','trading'):
            p=self.data/name
            p.mkdir(mode=0o700,parents=True)
            (p/'seed').write_bytes(b'synthetic')
        self.before=d.inventory(self.data)

    def cycle(self,version):
        fake_app(self.old,version)
        d.install(self.new)
        self.assertEqual(d.app_version(self.old),d.VERSION)
        saved,=self.base.glob('data.backup-*')
        tag=saved.name.split('.backup-')[-1]
        self.assertEqual(stat.S_IMODE(saved.stat().st_mode),0o700)
        self.assertEqual(d.inventory(saved),self.before)
        (d.DATA/'harness/seed').write_bytes(b'new synthetic session')
        (d.DATA/'trading/order').write_bytes(b'paper')
        after=d.inventory(d.DATA)
        d.rollback(tag)
        self.assertEqual(d.app_version(self.old),version)
        self.assertEqual(d.app_version(self.base/f'MoneyAgent.upgraded-{tag}.app'),d.VERSION)
        kept,=self.base.glob('data.backup-*.upgraded-*')
        self.assertEqual(d.inventory(kept),after)
        self.assertEqual(d.inventory(self.data),self.before)
        self.assertEqual(d.inventory(saved),self.before)
        self.assertRaises(RuntimeError,d.clone_verified,self.data,saved)
    def test_version_source(self):
        import json
        self.assertEqual(d.VERSION,json.loads((d.ROOT/'src-tauri/tauri.conf.json').read_text())['version'])
    def test_no_mixed_identity(self):
        fake_app(self.old,'0.4.1')
        p=self.old/'Contents/Info.plist'
        v=plistlib.loads(p.read_bytes())
        v['CFBundleIdentifier']=d.IDENT.removesuffix('.licensetest')
        self.assertNotEqual(v['CFBundleIdentifier'], d.IDENT)
        p.write_bytes(plistlib.dumps(v))
        with patch.object(d, 'quit_app') as quit_app:
            self.assertRaisesRegex(RuntimeError,'身份不符',d.install,self.new)
            quit_app.assert_not_called()
        self.assertEqual(d.inventory(self.data),self.before)
        self.assertFalse(list(self.base.glob('data.backup-*')))
    def test_0110(self):self.cycle('0.11.0')
    def test_041(self):self.cycle('0.4.1')
    def test_0100(self):self.cycle('0.10.0')
    def test_090(self):self.cycle('0.9.0')
    def test_incomplete(self):
        fake_app(self.old,'0.9.0')
        with patch.object(d.sp,'run',return_value=None):
            self.assertRaises(RuntimeError,d.install,self.new)
        self.assertEqual(d.app_version(self.old),'0.9.0')
        self.assertEqual(d.inventory(d.DATA),self.before)
    def test_reject_unknown(self):
        fake_app(self.old,'0.2.0')
        self.assertRaises(RuntimeError,d.install,self.new)
        self.assertRaises(RuntimeError,d.rollback,'../anything')

if __name__=='__main__':
    with contextlib.redirect_stdout(io.StringIO()):
        unittest.main()
