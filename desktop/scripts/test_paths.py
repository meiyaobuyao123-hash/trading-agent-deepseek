"""The suite owns each new directory. Never follow a link into a user tree."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import pwd
import re
import shutil
import stat
import subprocess
import uuid

DESKTOP = Path(__file__).resolve().parents[1]
CORE = DESKTOP.parents[1] / 'trading-core'
NODE_SPEC = json.loads((DESKTOP/'runtime/node-version.json').read_bytes())
NODE = DESKTOP/'.build'/('node-v'+NODE_SPEC['version']+'-'+NODE_SPEC['platform'])/'bin/node'
HARNESS_VERSION = json.loads((DESKTOP/'runtime/package.json').read_bytes())['dependencies']['@deepseek-ai/dsh']
SUPPORT = Path(pwd.getpwuid(os.geteuid()).pw_dir) / 'Library/Application Support'
TEST_ID = 'com.wenruiwei.tradingagent.deepseek.test'
BASE = SUPPORT / TEST_ID
# The manual preview may still be running from target. Only these two build roots are valid.
TEST_TARGET = DESKTOP / ('target/ui-review' if os.environ.get('DSH_UI_SEPARATE_TARGET')=='1' else 'target')
APP = TEST_TARGET / 'aarch64-apple-darwin/debug/bundle/macos/MoneyAgent Test.app'
BROKER = DESKTOP / '.build/m1-fixture/test-broker.mjs'
RELEASE = DESKTOP / 'target/aarch64-apple-darwin/release/bundle/macos/MoneyAgent.app'
NAME = re.compile(r'run-[a-f0-9]{32}')


def directory(p):
    meta = p.lstat()
    if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.geteuid()
            or stat.S_IMODE(meta.st_mode) != 0o700 or p.resolve(strict=True) != p):
        raise RuntimeError('测试目录的权限、所有权或真实路径不合规')
    return meta.st_dev, meta.st_ino


def test_app():
    conf = json.loads((DESKTOP / 'src-tauri/tauri.test.conf.json').read_text())
    exe = APP / 'Contents/MacOS/deepseek-harness-desktop'
    if conf['identifier'] != TEST_ID or conf['productName']+'.app' != APP.name or exe.resolve(strict=True) != exe:
        raise SystemExit('拒绝非独立测试版')
    info = plistlib.loads((APP / 'Contents/Info.plist').read_bytes())
    if info.get('CFBundleIdentifier') != TEST_ID or info.get('CFBundleName') != conf['productName']:
        raise SystemExit('拒绝启动正式标识或非测试版')
    binary = exe.read_bytes()
    if any(flag not in binary for flag in (b'--m1-test-data', b'--m1-test-broker')):
        raise SystemExit('未包含测试模式')
    return exe


def checked_run(value, fresh=False):
    path = Path(value)
    if path.parent != BASE or not NAME.fullmatch(path.name):
        raise ValueError('不是本轮独立目录')
    directory(BASE)
    if fresh:
        if os.path.lexists(path):
            raise ValueError('拒绝已有路径')
    else:
        directory(path)
    return path


def fresh_path():
    return checked_run(BASE / ('run-'+uuid.uuid4().hex), True)


def receipt(path):
    stamp = path / '.test-owner'
    info = stamp.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_size != 32:
        raise RuntimeError('测试目录标记不合规')
    return stamp.read_text()


def trim_failed():
    # Keep at most three failed roots. Unmarked legacy directories, active runs,
    # replacements and symlinks are never candidates for automatic deletion.
    existing = [p for p in BASE.iterdir() if NAME.fullmatch(p.name)]
    for p in sorted(existing, key=lambda x: x.lstat().st_birthtime):
        if len(existing) <= 3:
            break
        try:
            identity = directory(checked_run(p))
            mark = p / '.failed-isolation'
            if not stat.S_ISREG(mark.lstat().st_mode):
                continue
            owner = receipt(p)
            if not re.fullmatch('[0-9a-f]{32}',owner) or json.loads(mark.read_text()) != [p.name,owner,*identity]:
                continue
        except (ValueError, OSError, RuntimeError):
            continue
        if directory(p)!=identity or not shutil.rmtree.avoids_symlink_attacks:
            raise RuntimeError('无法安全轮换失败目录')
        shutil.rmtree(p)
        existing.remove(p)
    if len(existing)>3:
        raise RuntimeError('缺少可核验归属的失败目录，保留现场')


class Runs:
    def __init__(self):
        if SUPPORT.resolve(strict=True) != SUPPORT:
            raise RuntimeError('测试根上级路径异常')
        BASE.mkdir(mode=0o700, exist_ok=True)
        self.anchor = directory(BASE)
        self.data = fresh_path()
        self.data.mkdir(mode=0o700)
        self.identity = directory(self.data)
        self.app = fresh_path()
        self.marker = uuid.uuid4().hex
        with (self.data/'.test-owner').open('x') as out:
            out.write(self.marker)
        os.environ.update(DSH_TEST_RUN=str(self.data), DSH_TEST_APP_RUN=str(self.app),
                          DSH_TEST_OWNER=self.marker)

    def retain_failure(self):
        if directory(BASE)!=self.anchor or directory(self.data)!=self.identity:
            raise RuntimeError('目录被替换')
        for p in [self.data,self.app]:
            if not os.path.lexists(p):
                continue
            identity = directory(checked_run(p))
            if receipt(p)!=self.marker:
                raise RuntimeError('非本轮测试路径')
            with (p/'.failed-isolation').open('x') as f:
                json.dump([p.name,self.marker,*identity],f)
        trim_failed()

    def clean_success(self):
        if self.anchor != directory(BASE) or directory(self.data) != self.identity:
            raise RuntimeError('目录已被替换，停止清理')
        app = checked_run(self.app)
        if receipt(app) != self.marker or receipt(self.data) != self.marker:
            raise RuntimeError('非本轮创建的测试目录，停止清理')
        if not shutil.rmtree.avoids_symlink_attacks:
            raise RuntimeError('需要防止符号链接竞态的清理接口')
        shutil.rmtree(app)
        shutil.rmtree(self.data)


def production_running():
    rows = subprocess.check_output(['/bin/ps','-axo','comm='], text=True).splitlines()
    # A pre-rename test preview may still be open. Recognize only the exact
    # debug paths with verified test identifiers, never a name substring.
    debug_paths = {DESKTOP / parent / 'aarch64-apple-darwin/debug/bundle/macos' /
                   (name + '.app') / 'Contents/MacOS/deepseek-harness-desktop'
                   for parent in ('target', 'target/ui-review')
                   for name in ('DeepSeek Trading Agent Test', 'MoneyAgent Test')}
    for row in rows:
        if not row.strip().endswith('deepseek-harness-desktop'):
            continue
        exe = Path(row.strip())
        if exe not in debug_paths or exe.resolve() != exe:
            return True
        info = exe.parents[1] / 'Info.plist'
        if info.is_symlink() or not info.is_file():
            return True
        metadata = plistlib.loads(info.read_bytes())
        if (metadata.get('CFBundleIdentifier') != TEST_ID or
                metadata.get('CFBundleName') != exe.parents[2].stem):
            return True
    return False


def metadata_digest():
    """隔离-10。只对相对路径、大小、修改时间和权限做内存摘要，不跟随链接。"""
    if production_running():
        return None
    root = SUPPORT / 'com.wenruiwei.tradingagent.deepseek'
    result = hashlib.sha256()
    def visit(fd, prefix):
        for entry in sorted(os.listdir(fd)):
            s = os.stat(entry, dir_fd=fd, follow_symlinks=False)
            rel = prefix + entry
            result.update(json.dumps([rel,s.st_size,s.st_mtime_ns,stat.S_IMODE(s.st_mode)]).encode())
            if stat.S_ISDIR(s.st_mode):
                child = os.open(entry, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=fd)
                try:
                    visit(child, rel + '/')
                finally:
                    os.close(child)
    try:
        fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            visit(fd, '')
        finally:
            os.close(fd)
    except OSError:
        if production_running():
            return None
        raise RuntimeError('无法完成隔离-10 目录元数据检查') from None
    return result.digest()
