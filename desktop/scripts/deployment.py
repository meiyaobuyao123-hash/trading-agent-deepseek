"""Explicit install or rollback only. Never invoke the app, model or Keychain."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess as sp
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / 'src-tauri/tauri.conf.json').read_bytes())
IDENT = MANIFEST['identifier']
VERSION = MANIFEST['version']
SUPPORTED = ('0.4.1', '0.9.0', '0.10.0', '0.11.0', '0.14.0', '0.14.1', '0.15.0', '0.15.1', '0.15.2', '0.15.3', '0.15.4', '0.15.5', '0.16.0', '0.16.1', '0.17.0', '0.17.1', '0.17.2', '0.18.0')
APP = Path('/Applications/MoneyAgent.app')
DATA = Path.home() / 'Library/Application Support' / IDENT


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def real_folder(path):
    require(path.is_dir() and path.resolve(strict=True) == path, '目录缺失或路径存在符号链接')


def empty(path):
    require(not os.path.lexists(path), '目标已存在，停止以免覆盖')


def inventory(base):
    real_folder(base)
    result = {}
    def failed(_):
        raise RuntimeError('无法完整遍历，停止安装')
    for root, dirs, files in os.walk(base, followlinks=False, onerror=failed):
        for name in dirs + files:
            p = Path(root) / name
            st = p.lstat()
            kind = stat.S_IFMT(st.st_mode)
            require(kind in (stat.S_IFLNK, stat.S_IFDIR, stat.S_IFREG), '发现活动套接字或特殊文件，无法完整备份')
            result[str(p.relative_to(base))] = (kind, 0 if kind == stat.S_IFDIR else st.st_size)
    return result


def clone_verified(src, dst, private=True):
    real_folder(dst.parent)
    empty(dst)
    before = inventory(src)
    require(bool(before), '拒绝空目录备份')
    dst.mkdir(mode=0o700)
    sp.run(['/usr/bin/ditto', src, dst], check=True, stderr=sp.DEVNULL)
    if private:
        dst.chmod(0o700)
        require(stat.S_IMODE(dst.stat().st_mode) == 0o700, '备份权限错误')
    require(before == inventory(src) == inventory(dst), '复制前后清单、文件数量或字节数不一致')
    return len(before), sum(n for _, n in before.values())


def backup(data):
    real_folder(data)
    require(data.stat().st_uid == os.getuid(), '数据目录的所有者不符')
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:8]
    target = data.with_name(data.name + '.backup-' + stamp)
    n, total = clone_verified(data, target)
    print('已核对备份', target.name, n, '项', total, '字节', flush=True)
    return target


def move(src, dest):
    real_folder(src)
    empty(dest)
    os.rename(src, dest)


def keep_execution(data, target, saved):
    # Orders can arrive between the backup and rollback. Carry the *entire*
    # private execution directory forward, including nonces, WAL and orphan refs.
    import sqlite3
    sub = Path('trading/execution')
    old, current, new = saved/sub, data/sub, target/sub
    if not any(os.path.lexists(x) for x in (current, old)):
        return
    real_folder(current)
    for path in (current, old):
        if os.path.lexists(path):
            real_folder(path)
    previous = old/'trade.db'
    latest = current/'trade.db'
    require(not previous.exists() or latest.exists(), '当前账本缺失，禁止退回')
    def counts(db):
        if not os.path.lexists(db):
            return [0]*3
        entry = db.lstat()
        require(stat.S_ISREG(entry.st_mode) and entry.st_nlink==1 and entry.st_uid==os.getuid(), '账本不是本人的独立文件')
        # The read-only interface of the old reader; no private fields are selected.
        conn = sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=1)
        try:
            conn.execute('PRAGMA trusted_schema=OFF')
            conn.execute('PRAGMA query_only=ON')
            require(conn.execute('PRAGMA quick_check').fetchone()==('ok',), '交易账本检查失败')
            result=[]
            for table, cols in [('orders','id strategy stamp body'), ('fills','id cumulative qty cost fee at'), ('grants','id body stopped'), ('audit','seq at ref event'), ('prefs','id body'), ('daily','day bucket loss')]:
                conn.execute('SELECT '+','.join(cols.split())+' FROM '+table+' LIMIT 0')
                if table in ('orders','fills','grants'):
                    result.append(conn.execute('SELECT count(*) FROM '+table).fetchone()[0])
            return result
        finally:
            conn.close()
    before, now = counts(previous), counts(latest)
    require(all(b>=a for a,b in zip(before,now)), '账本记录减少，禁止退回，请到平台核对')
    if os.path.lexists(new):
        move(new, target.with_name(target.name+'.original-execution'))
    new.parent.mkdir(mode=0o700,exist_ok=True)
    real_folder(new.parent)
    if inventory(current):
        clone_verified(current,new)
    else:
        new.mkdir(mode=0o700)
    require(counts(new/'trade.db')==now, '回退副本无法打开，禁止退回，请到平台核对')


def restore(data, saved):
    real_folder(saved)
    require(saved.parent == data.parent and saved.name.startswith(data.name + '.backup-')
            and saved.stat().st_uid == os.getuid() and stat.S_IMODE(saved.stat().st_mode) == 0o700,
            '备份路径或权限不符')
    temp = saved.with_name(saved.name + '.restoring-' + uuid.uuid4().hex)
    clone_verified(saved, temp)
    keep_execution(data, temp, saved)
    expected=inventory(temp)
    kept = saved.with_name(saved.name + '.upgraded-' + uuid.uuid4().hex)
    move(data, kept)
    try:
        move(temp, data)
    except BaseException:
        move(kept, data)
        raise
    require(inventory(data) == expected, '恢复后数据校验失败，停止并保留现场')
    print('升级后数据已另存', kept.name, flush=True)
    return kept


def app_version(app):
    real_folder(app)
    plist = app / 'Contents/Info.plist'
    require(plist.resolve(strict=True) == plist, '应用清单路径异常')
    p = plistlib.loads(plist.read_bytes())
    require(p['CFBundleIdentifier'] == IDENT and p['CFBundleName'] == 'MoneyAgent', '应用身份不符')
    return p['CFBundleShortVersionString']


def quit_app():
    # Match both the product identifier and the exact installed bundle. No forced termination.
    code = """ObjC.import('AppKit');
    const apps=$.NSRunningApplication.runningApplicationsWithBundleIdentifier($(ID));
    for(let i=0;i<apps.count;i++){
      const a=apps.objectAtIndex(i);
      if(a.bundleURL.path.js!=='/Applications/MoneyAgent.app')throw Error('有其他副本在运行');
      if(QUIT)a.terminate;
    }
    String(apps.count)"""
    def count(flag):
        script = code.replace('$(ID)', '$(' + json.dumps(IDENT) + ')').replace('if(QUIT)', 'if(' + flag + ')')
        return int(sp.check_output(['/usr/bin/osascript', '-l', 'JavaScript', '-e', script], timeout=4))
    deadline = time.monotonic() + 30
    if count('true'):
        while count('false'):
            require(time.monotonic() < deadline, '退出超时，未强制退出')
            time.sleep(.3)
    procs = sp.check_output(['/bin/ps', '-axo', 'comm='], text=True)
    require(not any(p.strip().startswith(str(APP) + '/') for p in procs.splitlines()), '仍有应用子进程')


def exchange(current, staged, aside):
    move(current, aside)
    try:
        move(staged, current)
    except BaseException:
        move(aside, current)
        raise


def verify_program(src, dest):
    # Compare only program trees. Never hash the application data or a link target.
    baseline = inventory(src)
    require(baseline == inventory(dest), '程序副本清单不一致')
    for name, (kind, _) in baseline.items():
        a, b = src / name, dest / name
        require(stat.S_IMODE(a.lstat().st_mode) == stat.S_IMODE(b.lstat().st_mode),
                '程序权限不符')
        if kind == stat.S_IFLNK:
            require(os.readlink(a) == os.readlink(b), '程序链接不符')
        if kind != stat.S_IFREG:
            continue
        with a.open('rb') as before, b.open('rb') as after:
            while True:
                chunk = before.read(1024 * 1024)
                require(chunk == after.read(1024 * 1024), '程序内容不符')
                if not chunk:
                    break


def private_programs(suffix, create=False):
    root = DATA.with_name(DATA.name + '.binaries-' + suffix)
    if create:
        real_folder(root.parent)
        empty(root)
        root.mkdir(mode=0o700)
    real_folder(root)
    require(stat.S_IMODE(root.stat().st_mode) == 0o700 and root.stat().st_uid == os.getuid(),
            '程序备份目录权限不符')
    require(root.stat().st_dev == APP.parent.stat().st_dev, '不支持跨卷替换，保留原应用')
    return root


def install(bundle):
    version = app_version(APP)
    require(version in SUPPORTED and app_version(bundle) == VERSION, '应用版本不符合升级路径')
    real_folder(DATA / 'harness')
    real_folder(DATA / 'trading')
    quit_app()
    saved = backup(DATA)
    suffix = saved.name.split('.backup-')[-1]
    private = private_programs(suffix, create=True)
    archived, staged, check = private/'previous', private/'next', private/'verified-copy'
    clone_verified(APP, check, False)
    require(app_version(check) == version, '旧程序副本版本异常')
    clone_verified(bundle, staged, False)
    require(app_version(staged) == VERSION, '复制的应用版本异常')
    verify_program(bundle, staged)
    verify_program(APP, check)
    quit_app()
    require(inventory(saved) == inventory(DATA), '备份后数据发生变化，取消替换')
    exchange(APP, staged, archived)
    try:
        require(app_version(APP) == VERSION and app_version(archived) == version, '替换后应用校验失败')
    except BaseException:
        exchange(APP, archived, private/'rejected')
        raise
    print('已替换，请保留以下退回编号', suffix)


def rollback(suffix):
    require(re.fullmatch(r'\d{8}-\d{6}-[a-f0-9]{8}', suffix), '退回编号无效')
    saved = DATA.with_name(DATA.name + '.backup-' + suffix)
    archive_dir = DATA.with_name(DATA.name + '.binaries-' + suffix)
    if os.path.lexists(archive_dir):
        private = private_programs(suffix)
        archived = private / 'previous'
        verify_program(private/'verified-copy', archived)
    else:
        # Preserve recovery for an older operation that stored the old app beside the current one.
        archived = APP.with_name('MoneyAgent.previous-' + suffix + '.app')
        require(app_version(archived) in SUPPORTED, '旧版应用身份不符')
        private = private_programs(suffix, create=True)
        clone_verified(archived, private/'verified-copy', False)
        verify_program(private/'verified-copy', archived)
    newer = private / 'withdrawn'
    require(app_version(APP) == VERSION and app_version(archived) in SUPPORTED, '旧版或当前应用身份不符')
    empty(newer)
    quit_app()
    kept=restore(DATA, saved)
    try:
        exchange(APP, archived, newer)
    except BaseException:
        if app_version(APP)==VERSION:
            exchange(DATA, kept, DATA.with_name(DATA.name + '.uninstalled-' + suffix))
        raise
    require(app_version(APP) in SUPPORTED, '旧版本校验失败，禁止启动')
    print('已恢复旧应用与升级前数据。保留新版应用、升级后的数据与原备份。')


if __name__ == '__main__':
    os.umask(0o077)
    p = argparse.ArgumentParser(description='只在审查通过且用户明确批准安装或退回时使用')
    p.add_argument('--personal',action='store_true',help='使用个人版应用标识与数据目录')
    cmd = p.add_subparsers(dest='command', required=True)
    i = cmd.add_parser('install')
    i.add_argument('dmg', type=Path)
    i.add_argument('--sha256', required=True)
    i.add_argument('--confirm-install', action='store_true', required=True)
    r = cmd.add_parser('rollback')
    r.add_argument('suffix')
    r.add_argument('--confirm-rollback', action='store_true', required=True)
    args = p.parse_args()
    if args.personal:
        require(IDENT.endswith('.licensetest'), '配置缺少体验标识')
        IDENT = IDENT.removesuffix('.licensetest')
        require(IDENT == 'com.wenruiwei.tradingagent.deepseek', '个人版应用标识不符')
        DATA = DATA.with_name(IDENT)
    if args.command == 'rollback':
        rollback(args.suffix)
    else:
        with args.dmg.open('rb') as file:
            h = hashlib.sha256()
            for block in iter(lambda: file.read(1048576), b''):
                h.update(block)
        require(h.hexdigest() == args.sha256, 'DMG 校验失败')
        mounts = plistlib.loads(sp.check_output(['/usr/bin/hdiutil', 'attach', '-readonly',
            '-nobrowse', '-noautoopen', '-plist', args.dmg.resolve()]))
        points = [Path(m['mount-point']) for m in mounts['system-entities'] if 'mount-point' in m]
        try:
            require(len(points) == 1, '安装盘卷数不符')
            install(points[0] / APP.name)
        finally:
            for point in points:
                sp.run(['/usr/bin/hdiutil', 'detach', point], check=True)
