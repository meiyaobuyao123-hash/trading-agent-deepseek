#!/usr/bin/env python3
"""只在 desktop/ 中准备依赖和构建产物，不使用既有 Harness 部署。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / '.build'


def environment():
    paths = {
        'CARGO_HOME': BUILD / 'cargo', 'CARGO_TARGET_DIR': ROOT / 'target',
        'XDG_CACHE_HOME': BUILD / 'cache', 'TMPDIR': BUILD / 'tmp',
        'CLANG_MODULE_CACHE_PATH': BUILD / 'clang',
        'npm_config_cache': BUILD / 'npm', 'npm_package_config_node_gyp_devdir': BUILD / 'node-gyp',
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    env = {'PATH': os.environ.get('PATH', os.defpath), 'LANG': 'en_US.UTF-8'}
    env.update({key: str(path) for key, path in paths.items()})
    for key in ['RUSTUP_HOME', 'RUSTUP_TOOLCHAIN', 'DEVELOPER_DIR', 'SDKROOT']:
        if key in os.environ:
            env[key] = os.environ[key]
    for kind in ['user', 'global']:
        config = BUILD / ('npm-' + kind + '.rc')
        config.touch(exist_ok=True)
        env['npm_config_' + kind + 'config'] = str(config)
    env.update(npm_config_audit='false', npm_config_fund='false', npm_config_update_notifier='false')
    return env


def run(command, env, cwd=ROOT):
    print('+', ' '.join(str(item) for item in command), flush=True)
    subprocess.run([str(item) for item in command], env=env, cwd=cwd, check=True)


def prepare(env):
    spec = json.loads((ROOT / 'runtime/node-version.json').read_text())
    filename = 'node-v' + spec['version'] + '-' + spec['platform'] + '.tar.gz'
    archive = BUILD / 'downloads' / filename
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        temporary = archive.with_suffix('.part')
        print('下载官方 Node.js：', filename, flush=True)
        with urllib.request.urlopen('https://nodejs.org/dist/v' + spec['version'] + '/' + filename, timeout=60) as source, temporary.open('wb') as target:
            shutil.copyfileobj(source, target)
        temporary.rename(archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != spec['sha256']:
        raise SystemExit('官方 Node 二进制 SHA-256 校验失败；停止构建。')
    unpacked = BUILD / filename.removesuffix('.tar.gz') if hasattr(str, 'removesuffix') else BUILD / filename[:-7]
    node = unpacked / 'bin/node'
    if not node.exists():
        with tarfile.open(archive) as package:
            for entry in package.getmembers():
                destination = os.path.abspath(BUILD / entry.name)
                if not destination.startswith(str(BUILD) + '/'):
                    raise SystemExit('归档路径不安全。')
            package.extractall(BUILD)
    npm = unpacked / 'lib/node_modules/npm/bin/npm-cli.js'
    env['PATH'] = str(node.parent) + os.pathsep + env['PATH']
    run([node, '--version'], env)
    for directory in [ROOT, ROOT / 'runtime']:
        arguments = ['ci'] if (directory / 'package-lock.json').exists() else ['install', '--save-exact']
        if directory.name == 'runtime':
            arguments += ['--omit=dev']
        run([node, npm, *arguments, '--no-audit', '--no-fund'], env, directory)
    run([node, ROOT / 'scripts/frontend.mjs'], env)
    run([node, ROOT / 'node_modules/@tauri-apps/cli/tauri.js', 'icon', ROOT / 'assets/icon.svg', '--output', BUILD / 'icons'], env)
    resources = BUILD / 'resources'
    harness = resources / 'harness'
    if harness.exists():
        shutil.rmtree(harness)
    harness.mkdir(parents=True)
    shutil.copytree(ROOT / 'runtime/node_modules', harness / 'node_modules', symlinks=True)
    for name in ['package.json', 'package-lock.json', 'desktop-entry.mjs']:
        shutil.copy2(ROOT / 'runtime' / name, harness / name)
    shutil.copytree(ROOT / 'runtime/trading', harness / 'trading')
    (resources / 'node/bin').mkdir(parents=True, exist_ok=True)
    shutil.copy2(node, resources / 'node/bin/node')
    shutil.copy2(unpacked / 'LICENSE', resources / 'node/LICENSE')
    # 独立生产依赖树，不复制构建CLI或相邻源码。
    trading_runtime=ROOT / 'trading-runtime'
    run([node,npm,'ci' if (trading_runtime/'package-lock.json').exists() else 'install','--omit=dev','--no-audit','--no-fund'],env,trading_runtime)
    trading=resources / 'trading'
    if trading.exists(): shutil.rmtree(trading)
    trading.mkdir()
    shutil.copytree(trading_runtime/'node_modules',trading/'node_modules',symlinks=True)
    shutil.copy2(trading_runtime/'package.json',trading/'package.json')
    build_exchange_helper(env, trading)

    # PTY 实际启动无副作用的 /usr/bin/true，验证原生模块和自带 Node 的 ABI 匹配。
    run([node, '--input-type=module', '-e', "import {createRequire} from 'node:module';const r=createRequire(import.meta.url);const p=r('node-pty').spawn('/usr/bin/true',[],{cwd:process.env.TMPDIR,env:{PATH:'/usr/bin:/bin'}});p.onExit(e=>process.exit(e.exitCode));"], env, harness)
    return node


def build_exchange_helper(env, trading):
    config = json.loads((ROOT / 'src-tauri/tauri.conf.json').read_text())
    helper_info = BUILD / 'exchange-info.plist'
    # 助手未使用开发者证书签名。随 App 改名会改变嵌入的 plist 和二进制，
    # 可能触发已有钥匙串项重新授权。只固定助手的内部名称，保持旧版字节一致。
    helper_info.write_bytes(plistlib.dumps({
        'CFBundleIdentifier': config['identifier'],
        'CFBundleName': 'DeepSeek Trading Agent',
    }))
    helper_package = trading / 'node_modules/@trading-agent/trading-core'
    run(['/usr/bin/xcrun', 'swiftc', '-O', '-module-cache-path', BUILD / 'clang',
         helper_package / 'native/exchange-helper.swift', '-o', helper_package / 'dist/exchange-helper',
         '-Xlinker', '-sectcreate', '-Xlinker', '__TEXT', '-Xlinker', '__info_plist',
         '-Xlinker', helper_info], env)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare-only', action='store_true')
    arguments = parser.parse_args()
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise SystemExit('本脚本仅支持 Apple 芯片 macOS。')
    env = environment()
    node = prepare(env)
    if arguments.prepare_only:
        return
    run([node, ROOT / 'node_modules/@tauri-apps/cli/tauri.js', 'build', '--target', 'aarch64-apple-darwin', '--bundles', 'app', '--no-sign', '--no-binary-patching', '--ci', '--', '--locked'], env)
    config = json.loads((ROOT / 'src-tauri/tauri.conf.json').read_text())
    app_name = config['productName']
    app = ROOT / 'target/aarch64-apple-darwin/release/bundle/macos' / (app_name + '.app')
    output = ROOT / 'dist'
    output.mkdir(exist_ok=True)
    dmg = output / (app_name + '_' + config['version'] + '_aarch64.dmg')
    if dmg.exists():
        raise SystemExit('保留已有 DMG，拒绝覆盖')
    staging = BUILD / 'dmg-root'
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir()
    run(['/bin/cp', '-a', '-c', app, staging / app.name], env)
    run(['/usr/bin/hdiutil', 'create', '-volname', app_name, '-srcfolder', staging, '-format', 'UDZO', dmg], env)
    print('应用：', app)
    print('磁盘映像：', dmg)


if __name__ == '__main__':
    main()
