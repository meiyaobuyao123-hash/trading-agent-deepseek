#!/usr/bin/env python3
"""只在 desktop/ 中准备依赖和构建产物，不使用既有 Harness 部署。"""
import importlib
import tempfile
from parity import check as parity
import argparse, re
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
    # Use a fresh directory for each approved framework build. Never patch installed packages.
    staged = Path(tempfile.mkdtemp(dir=BUILD,prefix='harness-ci-'))/'runtime'
    staged.mkdir()
    for item in ('package.json','package-lock.json'):
        shutil.copy2(ROOT/'runtime'/item,staged/item)
    for directory in [ROOT, staged]:
        arguments = ['ci'] if (directory / 'package-lock.json').exists() else ['install', '--save-exact']
        if directory.name == 'runtime':
            arguments += ['--omit=dev','--ignore-scripts']
        run([node, npm, *arguments, '--no-audit', '--no-fund'], env, directory)
    run([node, ROOT / 'node_modules/@tauri-apps/cli/tauri.js', 'icon', ROOT / 'assets/icon.svg', '--output', BUILD / 'icons'], env)
    resources = BUILD / 'resources'
    harness = resources / 'harness'
    if harness.exists():
        shutil.rmtree(harness)
    harness.mkdir(parents=True)
    shutil.copytree(staged / 'node_modules', harness / 'node_modules', symlinks=True)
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
    importlib.import_module('check-brand').verify_exchange_helper(trading.parent)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--cached', action='store_true',help='复用已准备好的本地依赖，仍执行一致性与完整资源核对')
    parser.add_argument('--check-only',action='store_true')
    parser.add_argument('--app-only',action='store_true',help='执行正式产物校验，不生成磁盘映像')
    parser.add_argument('--negative-method',action='store_true',help='在临时副本去掉 refresh，必须失败')
    parser.add_argument('--license-qa',action='store_true',help='仅供独立模拟测试，不能安装或分发')
    parser.add_argument('--personal',action='store_true',help='本机个人体验，沿用正式数据标识')
    arguments = parser.parse_args()
    if arguments.personal and arguments.license_qa:sys.exit('不可混用体验与测试构建')
    if arguments.license_qa:
        q=Path(os.environ.get("MA_TEST_ROOT",""))
        if not re.fullmatch(r"/private/tmp/ma12\.[A-Za-z0-9]{6}",str(q)) or q.resolve()!=q or not (q/'.moneyagent-local-v2').is_file() or q.stat().st_mode&0o077:
            raise SystemExit("缺少专用临时测试根")
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise SystemExit('本脚本仅支持 Apple 芯片 macOS。')
    env = environment()
    env['CARGO_NET_OFFLINE']='true'
    if os.environ.get('MONEYAGENT_SALE'):
        raise SystemExit('禁止使用测试身份、公钥或回环体验地址对外发行。')
    resources=BUILD/'resources'
    if arguments.negative_method:
        with tempfile.TemporaryDirectory(dir=BUILD) as temporary:
            web=Path(temporary)/'web'
            shutil.copytree(resources/'web',web)
            manifest=web/'entrances.json'
            obj=json.loads(manifest.read_bytes())
            del obj['methods']['refresh']
            manifest.write_text(json.dumps(obj))
            parity(resources,web)
        raise SystemExit('反例没有被检测到')
    if arguments.check_only:
        parity(resources)
        return
    lock=json.loads((ROOT/'runtime/package-lock.json').read_bytes())['packages']
    package=lock['node_modules/@deepseek-ai/dsh']
    if (lock['']['dependencies']['@deepseek-ai/dsh'] != '0.4.0-rc.1' or package['version']!='0.4.0-rc.1'
            or package['integrity']!='sha512-Z255EeeCHrUA7b/4Wp2nR0NvlpqN/rG2Yd3Axci4/7ddnvGd/gsjLcnGjVSIEDp07eav5ZRci3g16hSOmHbJfQ=='):
        raise SystemExit('Harness 版本或完整性不符合批准值')
    if arguments.cached:
        for name in ['package.json','package-lock.json']:
            if (ROOT/'runtime'/name).read_bytes()!=(resources/'harness'/name).read_bytes():
                raise SystemExit('Harness 缓存与源码锁定不一致')
        spec=json.loads((ROOT/'runtime/node-version.json').read_bytes())
        node=BUILD/('node-v'+spec['version']+'-'+spec['platform'])/'bin/node'
        env.update(CARGO_NET_OFFLINE='true',PATH=str(node.parent)+os.pathsep+env['PATH'])
        if node.read_bytes()!=(resources/'node/bin/node').read_bytes():raise SystemExit('Node 不一致')
        for item in ['desktop-entry.mjs','trading/trading.patch.yml','trading/trading-tools.mjs','trading/brand/lib/client.js']:
            shutil.copy2(ROOT/'runtime'/item,resources/'harness'/item)
        # Cached resources already contain the approved helper. Do not rewrite the dependency tree.
        importlib.import_module('check-brand').verify_exchange_helper(resources)
    else:
        node = prepare(env)
    shutil.copy2(ROOT/'assets/MoneyAgent.icns', BUILD/'icons/icon.icns')
    shutil.copy2(ROOT/'assets/icon_32x32.png', BUILD/'icons/32x32.png')
    if arguments.license_qa:env.update(LIVE_TRADING='1')
    if arguments.personal:
        # Compiler locations (including Cargo dependencies) must not expose a local home directory.
        env.update(MA_PERSONAL_BUILD='1', LIVE_TRADING='1', CARGO_ENCODED_RUSTFLAGS='--remap-path-prefix='+str(Path.home())+'=/build')
    importlib.import_module('stage_core').stage(ROOT,env,node,arguments.cached,personal=arguments.personal)
    parity(resources)
    subprocess.run(['python3','-B',ROOT/'scripts/prepare-license.py',*(['--personal'] if arguments.personal else []),*(['--qa'] if arguments.license_qa else [])],check=True)
    if arguments.prepare_only:
        return
    if arguments.personal:
        subprocess.run(['python3','-B',ROOT/'scripts/prepare-v3.py'],check=True)
    elif (resources/'license-helper-v3').exists():
        (resources/'license-helper-v3').unlink()
    override=[]
    if arguments.personal:
        ident=json.loads((ROOT/'src-tauri/tauri.conf.json').read_text())['identifier']
        assert ident.endswith('.licensetest')
        override=['--config',json.dumps({'identifier':ident.removesuffix('.licensetest')})]
        env['MA_PERSONAL_BUILD']='1'
    run([node, ROOT / 'node_modules/@tauri-apps/cli/tauri.js', 'build', *override, '--target', 'aarch64-apple-darwin', '--bundles', 'app', '--no-sign', '--no-binary-patching', '--ci', *(['--features','license-qa'] if arguments.license_qa else []), '--', '--locked'], env)
    config = json.loads((ROOT / 'src-tauri/tauri.conf.json').read_text())
    app_name = config['productName']
    app = ROOT / 'target/aarch64-apple-darwin/release/bundle/macos' / (app_name + '.app')
    importlib.import_module('check-brand').verify(arguments.personal)
    parity(app/'Contents/Resources/runtime')
    if arguments.personal:
        helper=app/'Contents/Resources/runtime/license-helper'
        if helper.read_bytes()!=(BUILD/'pinned-helpers/license-helper').read_bytes():
            raise SystemExit('打包后授权助手发生变化')
    binary=(app/'Contents/MacOS/deepseek-harness-desktop').read_bytes()
    if any(flag in binary for flag in (b'--m1-test-data',b'--m1-test-broker',b'DSH_TEST_PIPE')):
        raise SystemExit('发行包含测试入口')
    if (b'MA_ISOLATED_TRIAL' in binary) != arguments.license_qa:raise SystemExit('测试版与发行版区分失败')
    if not arguments.license_qa:
        runtime=app/'Contents/Resources/runtime'
        for artifact in [binary,*(p.read_bytes() for p in (runtime/'trading').rglob('*.mjs'))]:
            if any(b in artifact for b in (b'qa-feed.mjs', b'gateProgress', b'gate-local', b'LOCAL_BINANCE_FIXTURE', b'feed-count', b'isolated feed', b'__testDataFeed', b'MA_ISOLATED_TRIAL',b'public-fixture.mjs')):
                raise SystemExit('个人安装包含模拟行情代码')
        if any(p.name in {'qa-feed.mjs','public-fixture.mjs','ths-fixture.mjs'} for p in runtime.rglob('*.mjs')):
            raise SystemExit('发现测试行情模块')
    if arguments.license_qa or arguments.personal:
        # 通知中心需要以本地应用标识识别主程序。嵌套助手保持原始字节和身份。
        frozen_helpers=[app/'Contents/Resources/runtime'/f for f in ('license-helper','trading/pinned/provider-helper','trading/node_modules/@trading-agent/trading-core/dist/exchange-helper')]
        if arguments.personal:
            extra=app/'Contents/Resources/runtime/license-helper-v3'
            if extra.read_bytes()!=(BUILD/'pinned-helpers/resume/license-helper-v3').read_bytes():sys.exit('新版助手摘要不符')
            frozen_helpers.extend([runtime/'trading/pinned/renew-helper',extra,app/'Contents/Resources/runtime/trading/pinned/trade-helper'])
        before=[f.read_bytes() for f in frozen_helpers]
        run(['/usr/bin/codesign','--force','--sign','-',app],env)
        run(['/usr/bin/codesign','--verify',app],env)
        if any(f.read_bytes()!=b for f,b in zip(frozen_helpers,before)):
            raise SystemExit('签名改变了助手')
    apple = None
    if arguments.personal:
        from apple_release import AppleRelease, select
        identity = select()
        if identity:
            # Check pinned, immutable inputs above; sign the resulting copy inside-out.
            apple = AppleRelease(identity)
            apple.app(app)
        else:
            print('没有可用的 Apple Developer ID，保留本机签名。')
    if arguments.app_only:
        return
    output = ROOT / 'dist'
    if arguments.personal:output=output/'personal'
    if arguments.license_qa:output=output/'isolated-qa'
    output.mkdir(parents=True,exist_ok=True)
    dmg = output / (app_name + '_' + config['version'] + '_aarch64.dmg')
    if dmg.exists():
        raise SystemExit('保留已有 DMG，拒绝覆盖')
    staging = BUILD / 'dmg-root'
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir()
    run(['/bin/cp', '-a', '-c', app, staging / app.name], env)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        candidate = Path(temp)/dmg.name
        run(['/usr/bin/hdiutil', 'create', '-volname', app_name, '-srcfolder', staging, '-format', 'UDZO', candidate], env)
        if apple:
            apple.dmg(candidate)
        os.link(candidate, dmg)

    print('应用：', app)
    print('磁盘映像：', dmg)


if __name__ == '__main__':
    main()
