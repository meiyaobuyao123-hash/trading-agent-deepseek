#!/usr/bin/env python3
"""本机无模型请求验证：去掉系统 Node，并将测试进程写入限制在应用数据目录。"""
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

from test_paths import APP, BROKER, DESKTOP, TEST_ID, checked_run, test_app
ROOT = DESKTOP
REPO = DESKTOP.parent
if sys.argv[2:] != ['--bundle', TEST_ID]:
    raise SystemExit('只接受指定独立测试标识，禁止启动正式版')
BINARY = test_app()
RUN = checked_run(os.environ['DSH_TEST_RUN'])
DATA = checked_run(os.environ['DSH_TEST_APP_RUN'], fresh=sys.argv[1]=='start')
RECORD = RUN / 'verification.json'
TEST_PATH = '/usr/bin:/bin:/usr/sbin:/sbin'


def source_hashes():
    output = subprocess.check_output(['git', 'ls-files', '--cached', '-z', '--','desktop'], cwd=REPO)
    result = {}
    for name in output.decode().split('\0'):
        if name:
            path = REPO / name
            if path.is_file():
                result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def command():
    # 测试约束，不改变发行版或 Harness 自身的默认沙箱配置。
    profile = '(version 1)(allow default)(deny file-write*)(allow file-write* (subpath ' + json.dumps(str(DATA)) + '))(allow file-write-data (literal "/dev/null"))(deny file-read* (subpath ' + json.dumps(str(Path.home() / 'Documents')) + '))'
    return ['/usr/bin/sandbox-exec', '-p', profile, str(BINARY), '--m1-test-data='+str(DATA), '--m1-test-broker='+str(BROKER)]


def start_process():
    if shutil.which('node', path=TEST_PATH):
        raise SystemExit('测试 PATH 中仍然存在 Node。')
    env = {'PATH': TEST_PATH, 'LANG': 'en_US.UTF-8', 'TMPDIR': str(RUN),
           'DSH_TEST_OWNER':os.environ['DSH_TEST_OWNER']}
    return subprocess.Popen(command(), env=env, cwd=RUN, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def alive(pid):
    return subprocess.run(['/bin/ps', '-p', str(pid)], capture_output=True).returncode == 0


def start():
    before = source_hashes()
    fresh_install = not (DATA / 'harness/storages/workspace.json').exists()
    process = start_process()
    for _ in range(180):
        if process.poll() is not None:
            raise SystemExit('App 提前退出：' + str(process.returncode) + '；查看应用数据目录的 logs/desktop-verification.log。')
        paths = list((DATA / 'runtime').glob('launch-' + str(process.pid) + '-*.json'))
        if paths:
            descriptor = json.loads(max(paths, key=lambda path: path.stat().st_mtime_ns).read_text())
            if descriptor['port'] in (3080,3090) or descriptor['origin'].rstrip('/')!='http://127.0.0.1:'+str(descriptor['port']) or not descriptor['launchUrl'].startswith(descriptor['origin'].rstrip('/')+'/?'):
                raise SystemExit('拒绝非测试地址')
            # 在测试 HTTP 请求之前检查真实持久化登记，不能只信任进程 cwd。
            expected_workspace = str(DATA / 'workspace')
            workspace_store = json.loads((DATA / 'harness/storages/workspace.json').read_text())
            registered_paths = []
            default_ids = []
            def visit_workspace(value):
                if isinstance(value, dict):
                    for key, child in value.items():
                        if key == 'path' and isinstance(child, str):
                            registered_paths.append(child)
                        elif key == 'defaultWorkspaceId':
                            default_ids.append(child)
                        else:
                            visit_workspace(child)
                elif isinstance(value, list):
                    for child in value:
                        visit_workspace(child)
            visit_workspace(workspace_store)
            if descriptor.get('workspace') != expected_workspace or registered_paths != [expected_workspace]:
                raise SystemExit('默认工作区未从启动时指向应用数据目录。')
            if not descriptor.get('defaultWorkspaceId') or default_ids != [descriptor['defaultWorkspaceId']]:
                raise SystemExit('官方默认工作区标记不正确。')
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            try:
                with opener.open(descriptor['launchUrl'], timeout=2) as response:
                    html = response.read().decode()
                    if response.status != 200 or 'DeepSeek Harness' not in html:
                        raise SystemExit('原版 Harness 页面校验失败。')
            except OSError:
                time.sleep(0.5)
                continue
            packaged_node = str((APP / 'Contents/Resources/runtime/node/bin/node').resolve())
            if descriptor['node'] != packaged_node:
                raise SystemExit('未使用打包的 Node。')
            manifest = json.loads((DATA / 'harness/profiles/web/package.json').read_text())
            bundles = manifest['dsh']['profile']['bundles']
            if bundles != ['@deepseek-ai/dsh-base', '@deepseek-ai/dsh-web-app']:
                raise SystemExit('不是原版 Web profile。')
            record = {'appPid': process.pid, 'nodePid': descriptor['pid'], 'port': descriptor['port'],
                      'node': descriptor['node'], 'nodeVersion': descriptor['nodeVersion'],
                      'workspace': expected_workspace, 'defaultWorkspaceId': descriptor['defaultWorkspaceId'],
                      'freshInstall': fresh_install,
                      'data': str(DATA), 'before': before}
            RECORD.write_text(json.dumps(record, indent=2) + '\n')

            print('HTTP_PAGE=200; ORIGINAL_PROFILE=True; SYSTEM_NODE_IN_PATH=False; WRITE_CONFINEMENT=application-data-only; DEFAULT_WORKSPACE_REGISTERED_BEFORE_HTTP=True')
            return
        time.sleep(0.5)
    raise SystemExit('启动超时；请先正常退出 App 后排查日志。')


def second_instance():
    record = json.loads(RECORD.read_text())
    if not alive(record['appPid']):
        raise SystemExit('第一个实例未运行。')
    second = start_process()
    code = second.wait(timeout=15)
    if code != 64 or not alive(record['appPid']) or not alive(record['nodePid']):
        raise SystemExit('单实例验证失败。')
    print('DUPLICATE_TEST_PATH_REFUSED=64; ORIGINAL_APP_AND_NODE_STILL_RUNNING=True')


def assert_stopped():
    record = json.loads(RECORD.read_text())
    for _ in range(40):
        if not alive(record['appPid']) and not alive(record['nodePid']):
            break
        time.sleep(0.25)
    else:
        raise SystemExit('App 或自带 Node 仍存活。')
    if record['port'] in (3080,3090):
        raise SystemExit('禁止访问正式服务')
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(('127.0.0.1', record['port'])) == 0:
            raise SystemExit('端口仍可连接。')
    if record['before'] != source_hashes():
        raise SystemExit('测试期间仓库源码发生变化，需要复核。')
    print('APP_AND_NODE_EXITED=True; PORT_RELEASED=True; REPOSITORY_SOURCE_UNCHANGED=True')


if __name__ == '__main__':
    actions = {'start': start, 'second': second_instance, 'stopped': assert_stopped}
    action = sys.argv[1] if len(sys.argv) == 4 else ''
    if action not in actions:
        raise SystemExit('用法：python3 scripts/verify-runtime.py {start|second|stopped} --bundle <测试标识>')
    actions[action]()
