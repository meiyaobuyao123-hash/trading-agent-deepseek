"""Isolated 0.2.2 baseline and MoneyAgent comparison. No production launch."""
import importlib
import json
import os
import plistlib
import shutil
import sys
import time

from test_paths import (Runs, DESKTOP, TEST_ID, APP, checked_run, receipt, metadata_digest, test_app)
upgrade = importlib.import_module('test-upgrade')
base = importlib.import_module('test-isolation')
images = ('welcome','expanded','home','collapsed','narrow')


class Review:
    def __init__(self, mode):
        self.mode=mode

    def executable(self):
        if self.mode in ('--mac','--web'):
            return test_app()
        assert self.mode=='--baseline'
        old=APP.parent/'DeepSeek Trading Agent Test.app'
        exe=old/'Contents/MacOS/deepseek-harness-desktop'
        assert exe.resolve(strict=True)==exe
        info=plistlib.loads((old/'Contents/Info.plist').read_bytes())
        assert info['CFBundleIdentifier']==TEST_ID
        assert info['CFBundleName']+'.app'==old.name and info['CFBundleShortVersionString']=='0.2.2'
        binary=exe.read_bytes()
        assert all(flag in binary for flag in (b'--m1-test-data',b'--m1-test-broker'))
        return exe

    def native(self,runs,issues):
        assert self.mode=='--mac'
        folder=checked_run(runs.app)/'runtime'
        for _ in range(160):
            if (folder/'brand-complete').exists():return
            time.sleep(.2)
        flag=folder/'brand-step.json'
        if flag.is_file() and flag.resolve()==flag:
            record=json.loads(flag.read_bytes())
            print('截图进度',{k:v for k,v in record.items() if k in ('step','active','key','ready') and type(v) in (int,bool)})
        issues.append('mac-capture')

    def export(self,runs,issues):
        assert receipt(checked_run(runs.app))==receipt(checked_run(runs.data))==runs.marker
        name=self.mode[2:]
        dest=DESKTOP/'.build'/('brand-'+name+'-'+runs.data.name)
        dest.mkdir(mode=0o700)
        if self.mode=='--mac':
            files={runs.app/'runtime'/('mac-'+k+'.png') for k in images}
        else:
            files={runs.data/('web-'+k+'.png') for k in images}
            files.add(runs.data/'web-layout.json')
            if self.mode=='--web':
                files.update(runs.data/('web-'+k+'.png') for k in ('english','chinese'))
        for p in files:
            if not p.exists():
                issues.append(p.name)
                continue
            assert p.is_file() and p.resolve()==p and p.stat().st_size<5000000
            shutil.copyfile(p,dest/p.name)
        print('证据',dest.name,flush=True)


def main():
    if not __debug__ or len(sys.argv)!=2 or sys.argv[1] not in ('--baseline','--brand','--mac','--web'):
        raise SystemExit('只接受 --baseline、--brand、--mac 或 --web')
    os.umask(0o077)
    os.chdir(DESKTOP)
    base.run([*base.PY,'scripts/check-isolation.py'])
    # Acknowledgement is persisted on the host. Each first launch needs a separate host.
    for mode in (('--mac','--web') if sys.argv[1]=='--brand' else (sys.argv[1],)):
        run(Review(mode))


def run(review):
    issues=[]
    runs=Runs()
    try:
        before=metadata_digest()
        try:
            upgrade.windows(runs,'close',issues,brand=review)
            base.security(runs)
            review.export(runs,issues)
        finally:
            after=metadata_digest()
            check='未比较' if None in (before,after) else '一致' if before==after else '不一致'
            print('隔离-10',check,flush=True)
            assert check!='不一致'
    except BaseException:
        runs.retain_failure()
        raise
    if issues:
        runs.retain_failure()
        sys.exit('未通过 '+','.join(issues))
    runs.clean_success()
    print('品牌截图检查通过')


if __name__=='__main__':
    main()
