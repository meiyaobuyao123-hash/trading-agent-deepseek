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
    (folder/'Contents').mkdir(parents=True, exist_ok=True)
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
        self.assertEqual(d.app_version(self.base/f'data.binaries-{tag}'/'withdrawn'),d.VERSION)
        kept,=self.base.glob('data.backup-*.upgraded-*')
        self.assertEqual(d.inventory(kept),after)
        self.assertEqual(d.inventory(self.data),self.before)
        self.assertEqual(d.inventory(saved),self.before)
        self.assertRaises(RuntimeError,d.clone_verified,self.data,saved)
    def test_one_installed_app_and_verified_copy_before_switch(self):
        fake_app(self.old,'0.4.1')
        data=self.data
        with patch.object(d,'exchange',wraps=d.exchange) as swap:
            d.install(self.new)
        saved,=self.base.glob('data.backup-*')
        tag=saved.name.split('.backup-')[-1]
        private=self.base/f'data.binaries-{tag}'
        self.assertEqual([self.old],list(self.base.glob('*.app')))
        self.assertEqual(stat.S_IMODE(private.stat().st_mode),0o700)
        self.assertEqual(d.app_version(private/'previous'), '0.4.1')
        self.assertEqual(d.app_version(private/'verified-copy'), '0.4.1')
        self.assertEqual(swap.call_args.args,(self.old,private/'next',private/'previous'))
        d.rollback(tag)
        self.assertEqual([self.old],list(self.base.glob('*.app')))
        self.assertEqual(d.app_version(private/'verified-copy'), '0.4.1')
        self.assertEqual(d.app_version(private/'withdrawn'),d.VERSION)
        self.assertEqual(d.inventory(data),self.before)
    def test_same_size_damage_in_preflight_never_replaces_installed_app(self):
        fake_app(self.old,'0.4.1')
        (self.old/'Contents/binary').write_bytes(b'A')
        original=d.clone_verified
        def damaged(src,dest,*args,**kw):
            result=original(src,dest,*args,**kw)
            if src==self.old:
                (dest/'Contents/binary').write_bytes(b'B')
            return result
        with patch.object(d,'clone_verified',side_effect=damaged),patch.object(d,'exchange') as swap:
            with self.assertRaisesRegex(RuntimeError,'程序内容'):
                d.install(self.new)
            swap.assert_not_called()
        self.assertEqual(d.app_version(self.old),'0.4.1')
        self.assertEqual(d.inventory(self.data),self.before)
    def test_failed_switch_original_returned(self):
        fake_app(self.old,'0.4.1')
        real_move=d.move
        def failure(src,dest):
            if src.name=='next' and dest==self.old:
                raise OSError('synthetic rename failure')
            real_move(src,dest)
        with patch.object(d,'move',side_effect=failure):
            self.assertRaises(OSError,d.install,self.new)
        self.assertEqual(d.app_version(self.old),'0.4.1')
        self.assertEqual(d.inventory(self.data),self.before)
    def test_old_backup_layout_compatible(self):
        fake_app(self.old,d.VERSION)
        snap=d.backup(self.data)
        tag=snap.name.split('.backup-')[-1]
        fake_app(self.base/f'MoneyAgent.previous-{tag}.app','0.4.1')
        (self.data/'trading/paper').write_bytes(b'synthetic')
        d.rollback(tag)
        self.assertEqual([self.old],list(self.base.glob('*.app')))
        self.assertEqual(d.app_version(self.old),'0.4.1')
        self.assertEqual(d.inventory(self.data), self.before)
        self.assertEqual(d.app_version(self.base/f'data.binaries-{tag}'/'withdrawn'),d.VERSION)
    def test_corrupt_previous_app_never_replaces_upgraded_data(self):
        fake_app(self.old,'0.4.1')
        d.install(self.new)
        snap,=self.base.glob('data.backup-*')
        tag=snap.name.split('.backup-')[-1]
        previous=self.base/f'data.binaries-{tag}'/'previous'
        (previous/'Contents/unexpected').write_bytes(b'extra')
        (self.data/'trading/paper').write_bytes(b'changed')
        active=d.inventory(self.data)
        with patch.object(d,'restore') as restore:
            self.assertRaisesRegex(RuntimeError,'副本清单',d.rollback,tag)
            restore.assert_not_called()
        self.assertEqual(d.inventory(self.data),active)
        self.assertEqual(d.app_version(self.old),d.VERSION)
    def test_refuse_redirected_program_and_changed_mode(self):
        fake_app(self.old,'0.4.1')
        clone=self.base/'clone'
        (self.old/'alias').symlink_to('Contents/Info.plist')
        d.clone_verified(self.old,clone,False)
        d.verify_program(self.old,clone)
        (clone/'Contents/Info.plist').chmod(0o700)
        self.assertRaisesRegex(RuntimeError,'权限',d.verify_program,self.old,clone)
        (clone/'Contents/Info.plist').chmod(stat.S_IMODE((self.old/'Contents/Info.plist').stat().st_mode))
        (clone/'alias').unlink()
        (clone/'alias').symlink_to('Contents/Else.plist')
        self.assertRaisesRegex(RuntimeError,'链接|清单',d.verify_program,self.old,clone)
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
    def test_0141(self):self.cycle('0.14.1')
    def test_0150(self):self.cycle('0.15.0')
    def test_0140(self):self.cycle('0.14.0')
    def test_personal_cycle(self):
        with patch.object(d,'IDENT',d.IDENT.removesuffix('.licensetest')):
            fake_app(self.new,d.VERSION)
            self.cycle('0.4.1')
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
